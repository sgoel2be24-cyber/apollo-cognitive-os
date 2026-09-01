"""APOLLO CLI entry point."""

from __future__ import annotations

import json
import math
import sqlite3
import subprocess
import sys
from pathlib import Path
from typing import Annotated

import typer
from rich.console import Console
from rich.table import Table

from apollo.citations.validator import CitationValidator
from apollo.core.config import ApolloSettings
from apollo.document.parser import MarkdownParser
from apollo.embeddings.indexer import EmbeddingIndexer
from apollo.embeddings.provider import EmbeddingProvider, create_embedding_provider
from apollo.embeddings.search import HybridSearch, SemanticSearch
from apollo.evaluation.phase2_runner import Phase2RetrievalEvaluator
from apollo.evaluation.runner import RetrievalEvaluator
from apollo.generation.evidence import EvidenceBuilder
from apollo.generation.models import (
    AnswerMode,
    EvidencePackage,
    RetrievalMode,
    StructuredAnswer,
    ValidationStatus,
)
from apollo.generation.pipeline import GroundedAnswerPipeline
from apollo.generation.provider import (
    GenerationError,
    GenerationProvider,
    create_generation_provider,
)
from apollo.generation.validation import AnswerValidator
from apollo.indexing.indexer import IndexStats, VaultIndexer
from apollo.retrieval.search import LexicalSearch, SearchField
from apollo.storage.database import ApolloDatabase
from apollo.vault.inventory import inventory_vault, write_manifest

app = typer.Typer(help="APOLLO Cognitive OS", no_args_is_help=True)
vault_app = typer.Typer(help="Read-only vault operations", no_args_is_help=True)
note_app = typer.Typer(help="Parse and inspect notes", no_args_is_help=True)
graph_app = typer.Typer(help="Inspect the typed graph", no_args_is_help=True)
citations_app = typer.Typer(help="Validate exact citations", no_args_is_help=True)
eval_app = typer.Typer(help="Run deterministic public evaluations", no_args_is_help=True)
embeddings_app = typer.Typer(help="Manage local embedding projections", no_args_is_help=True)
generation_app = typer.Typer(help="Manage bounded local grounded answers", no_args_is_help=True)
app.add_typer(vault_app, name="vault")
app.add_typer(note_app, name="note")
app.add_typer(graph_app, name="graph")
app.add_typer(citations_app, name="citations")
app.add_typer(eval_app, name="eval")
app.add_typer(embeddings_app, name="embeddings")
app.add_typer(generation_app, name="generation")
console = Console(stderr=True)


def _runtime(config: Path) -> tuple[ApolloSettings, ApolloDatabase]:
    settings = ApolloSettings.from_toml(config)
    database = ApolloDatabase(settings.data_path / "apollo.db", settings.vault_path)
    return settings, database


def _embedding_runtime(
    config: Path,
) -> tuple[ApolloSettings, ApolloDatabase, EmbeddingProvider]:
    settings, database = _runtime(config)
    provider = create_embedding_provider(settings.embeddings)
    return settings, database, provider


def _generation_runtime(
    config: Path,
    retrieval_mode: RetrievalMode | None = None,
) -> tuple[ApolloSettings, ApolloDatabase, GenerationProvider, GroundedAnswerPipeline]:
    settings, database = _runtime(config)
    disabled_marker = settings.data_path / "generation.disabled"
    if not settings.generation.enabled or disabled_marker.exists():
        raise ValueError("generation is disabled; Phase 1-2 retrieval remains available")
    if not settings.read_only or settings.existing_note_writes_enabled:
        raise ValueError("grounded generation requires a read-only vault")
    provider = create_generation_provider(
        settings.generation, settings.data_path / "generation-temporary"
    )
    mode = retrieval_mode or RetrievalMode(settings.generation.retrieval_mode)
    embedding_provider: EmbeddingProvider | None = None
    if (
        mode
        in {
            RetrievalMode.SEMANTIC,
            RetrievalMode.HYBRID,
            RetrievalMode.LEXICAL_FIRST,
            RetrievalMode.COMPARISON,
        }
        and settings.embeddings.provider != "none"
    ):
        embedding_provider = create_embedding_provider(settings.embeddings)
    semantic = SemanticSearch(database, embedding_provider) if embedding_provider else None
    hybrid = (
        HybridSearch(database, embedding_provider, settings.retrieval)
        if embedding_provider
        else None
    )
    builder = EvidenceBuilder(
        database,
        LexicalSearch(database),
        semantic,
        hybrid,
        provider,
        settings.generation,
    )
    return (
        settings,
        database,
        provider,
        GroundedAnswerPipeline(provider, builder, settings.generation),
    )


def _print_index_stats(stats: IndexStats) -> None:
    table = Table(title="APOLLO Index Run")
    table.add_column("Metric")
    table.add_column("Count", justify="right")
    for field in (
        "scanned_files",
        "parsed_files",
        "unchanged_files",
        "added_files",
        "updated_files",
        "removed_files",
        "renamed_files",
        "warnings",
        "errors",
        "duration_ms",
    ):
        table.add_row(field.replace("_", " ").title(), str(getattr(stats, field)))
    console.print(table)


@vault_app.command("inventory")
def inventory_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    output: Annotated[Path | None, typer.Option("--output", dir_okay=False)] = None,
    as_json: Annotated[bool, typer.Option("--json", help="Write manifest JSON to stdout")] = False,
    dry_run: Annotated[
        bool, typer.Option("--dry-run", help="Scan without writing a manifest")
    ] = False,
) -> None:
    """Inventory a vault without mutating any source file."""
    try:
        settings = ApolloSettings.from_toml(config)
        if not settings.read_only:
            raise ValueError("inventory requires read_only=true")
        manifest = inventory_vault(settings)
        destination = output or settings.data_path / "vault-manifest.json"
        if not dry_run:
            write_manifest(manifest, destination, settings.vault_path)
        if as_json:
            typer.echo(manifest.to_stable_json(), nl=False)
        else:
            table = Table(title="APOLLO Vault Inventory")
            table.add_column("Metric")
            table.add_column("Count", justify="right")
            table.add_row("Included files", str(len(manifest.records)))
            table.add_row("Markdown files", str(sum(item.is_markdown for item in manifest.records)))
            table.add_row("Exclusions", str(len(manifest.exclusions)))
            table.add_row("Duplicate groups", str(len(manifest.duplicate_hashes)))
            table.add_row("Case collisions", str(len(manifest.case_collisions)))
            table.add_row("Unreadable Markdown", str(len(manifest.unreadable_markdown)))
            table.add_row("Malformed Markdown", str(len(manifest.malformed_markdown)))
            console.print(table)
            if dry_run:
                console.print("[yellow]Dry run: no manifest written.[/yellow]")
            else:
                console.print(f"Manifest: {destination.resolve()}")
        if manifest.case_collisions or manifest.unreadable_markdown or manifest.malformed_markdown:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, ValueError, json.JSONDecodeError) as error:
        console.print(f"[red]Inventory failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@note_app.command("parse")
def parse_note_command(
    path: Annotated[str, typer.Argument(help="Vault-relative Markdown path")],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Parse one included note without writing to the vault or database."""
    try:
        settings = ApolloSettings.from_toml(config)
        manifest = inventory_vault(settings)
        normalized = path.replace("\\", "/").strip("/")
        allowed = {record.normalized_path for record in manifest.records if record.is_markdown}
        if normalized not in allowed:
            raise ValueError("note is absent or excluded by privacy policy")
        source_path = (settings.vault_path / Path(normalized)).resolve()
        source_path.relative_to(settings.vault_path.resolve())
        parsed = MarkdownParser().parse(normalized, source_path.read_text(encoding="utf-8"))
        if as_json:
            typer.echo(parsed.model_dump_json(indent=2))
        else:
            note = parsed.note
            console.print(
                f"[bold]{note.title}[/bold]: {len(note.headings)} headings, "
                f"{len(note.blocks)} blocks, {len(note.links)} links, "
                f"{len(note.tags)} tags, {len(note.findings)} findings"
            )
    except (OSError, ValueError) as error:
        console.print(f"[red]Parse failed:[/red] {error}")
        raise typer.Exit(code=1) from error


def _run_index(config: Path, rebuild: bool, as_json: bool) -> None:
    try:
        settings, database = _runtime(config)
        stats = VaultIndexer(settings, database).index(rebuild=rebuild)
        if as_json:
            typer.echo(stats.model_dump_json(indent=2))
        else:
            _print_index_stats(stats)
        if stats.errors or stats.warnings:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Indexing failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@vault_app.command("index")
def index_vault_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Incrementally index changed Markdown notes."""
    _run_index(config, False, as_json)


@vault_app.command("rebuild")
def rebuild_vault_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Transactionally rebuild the local index from canonical Markdown."""
    _run_index(config, True, as_json)


@vault_app.command("status")
def index_status_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show index counts and the most recent run without note contents."""
    try:
        _settings, database = _runtime(config)
        with database.connect() as connection:
            run = connection.execute(
                "SELECT * FROM index_runs ORDER BY started_at DESC,id DESC LIMIT 1"
            ).fetchone()
            counts = {
                table: int(connection.execute(f"SELECT COUNT(*) FROM {table}").fetchone()[0])
                for table in (
                    "notes",
                    "headings",
                    "blocks",
                    "links",
                    "tags",
                    "graph_nodes",
                    "graph_edges",
                )
            }
        payload = {"latest_run": dict(run) if run else None, "counts": counts}
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            table = Table(title="APOLLO Index Status")
            table.add_column("Object")
            table.add_column("Count", justify="right")
            for name, count in counts.items():
                table.add_row(name, str(count))
            console.print(table)
    except (OSError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Status failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@app.command("search")
def search_command(
    query: Annotated[str, typer.Argument()],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 10,
    path_filter: Annotated[str | None, typer.Option("--path")] = None,
    field: Annotated[SearchField, typer.Option("--field")] = "all",
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search indexed content with deterministic SQLite FTS5 ranking."""
    try:
        _settings, database = _runtime(config)
        results = LexicalSearch(database).search(
            query, limit=limit, path_filter=path_filter, field=field
        )
        if as_json:
            typer.echo(json.dumps([item.model_dump(mode="json") for item in results], indent=2))
        else:
            table = Table(title="APOLLO Lexical Search")
            table.add_column("Path")
            table.add_column("Location")
            table.add_column("Field")
            table.add_column("Score", justify="right")
            for item in results:
                location = f"L{item.citation.span.line_start}-{item.citation.span.line_end}"
                table.add_row(
                    item.normalized_path, location, item.matched_field, f"{item.lexical_score:.4f}"
                )
            console.print(table)
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Search failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@note_app.command("inspect")
def inspect_note_command(
    path: Annotated[str, typer.Argument(help="Indexed vault-relative path")],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect an indexed note structure; content is shown only with --json."""
    try:
        _settings, database = _runtime(config)
        normalized = path.replace("\\", "/").strip("/")
        with database.connect() as connection:
            row = connection.execute(
                "SELECT parsed_json,title FROM notes WHERE normalized_path=?", (normalized,)
            ).fetchone()
            if row is None:
                raise ValueError("indexed note not found")
            if as_json:
                typer.echo(str(row["parsed_json"]))
            else:
                counts = connection.execute(
                    """SELECT
                    (SELECT COUNT(*) FROM headings WHERE note_id=n.id),
                    (SELECT COUNT(*) FROM blocks WHERE note_id=n.id),
                    (SELECT COUNT(*) FROM links WHERE note_id=n.id)
                    FROM notes n WHERE normalized_path=?""",
                    (normalized,),
                ).fetchone()
                console.print(
                    f"[bold]{row['title']}[/bold]: {counts[0]} headings, "
                    f"{counts[1]} blocks, {counts[2]} links"
                )
    except (OSError, ValueError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Inspection failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@graph_app.command("neighbors")
def graph_neighbors_command(
    identifier: Annotated[str, typer.Argument(help="Graph node ID or indexed note path")],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect incoming and outgoing typed graph neighbors."""
    try:
        _settings, database = _runtime(config)
        with database.connect() as connection:
            note = connection.execute(
                "SELECT id FROM notes WHERE normalized_path=?", (identifier.replace("\\", "/"),)
            ).fetchone()
            node_id = str(note["id"]) if note else identifier
            rows = connection.execute(
                """SELECT e.edge_type,e.source_id,e.target_id,n.label,n.node_type
                FROM graph_edges e JOIN graph_nodes n
                ON n.id=CASE WHEN e.source_id=? THEN e.target_id ELSE e.source_id END
                WHERE e.source_id=? OR e.target_id=?
                ORDER BY e.edge_type,n.label COLLATE NOCASE,n.id""",
                (node_id, node_id, node_id),
            ).fetchall()
        payload = [dict(row) for row in rows]
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            table = Table(title=f"Graph Neighbors ({len(rows)})")
            table.add_column("Edge")
            table.add_column("Type")
            table.add_column("Label")
            for row in rows:
                table.add_row(str(row["edge_type"]), str(row["node_type"]), str(row["label"]))
            console.print(table)
    except (OSError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Graph inspection failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@citations_app.command("validate")
def validate_citations_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Validate every indexed citation against current source bytes."""
    try:
        settings, database = _runtime(config)
        result = CitationValidator(database, settings.vault_path).validate()
        if as_json:
            typer.echo(result.model_dump_json(indent=2))
        else:
            console.print(
                f"Citations: {result.valid}/{result.checked} valid, "
                f"{result.invalid} invalid, {result.source_mismatches} source mismatches"
            )
        if result.invalid:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Citation validation failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@eval_app.command("retrieval")
def retrieval_evaluation_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    corpus: Annotated[Path, typer.Option("--corpus", exists=True, dir_okay=False)] = Path(
        "evals/public/retrieval-v1.json"
    ),
    k: Annotated[int, typer.Option("--k", min=1, max=100)] = 5,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Run the frozen public lexical retrieval and citation evaluation."""
    try:
        _settings, database = _runtime(config)
        report = RetrievalEvaluator(LexicalSearch(database)).run(corpus, k=k)
        if as_json:
            typer.echo(report.model_dump_json(indent=2))
        else:
            console.print(report.metrics.model_dump_json(indent=2))
            console.print(f"Failed citation questions: {len(report.failures)}")
    except (OSError, ValueError, sqlite3.DatabaseError, json.JSONDecodeError) as error:
        console.print(f"[red]Evaluation failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@embeddings_app.command("build")
def build_embeddings_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Incrementally build local vectors; never downloads a model."""
    try:
        settings, database, provider = _embedding_runtime(config)
        result = EmbeddingIndexer(settings, database, provider).index()
        if as_json:
            typer.echo(result.model_dump_json(indent=2))
        else:
            console.print(
                f"Embedding run: {result.scanned_chunks} scanned, "
                f"{result.embedded_chunks} embedded, {result.reused_chunks} reused, "
                f"{result.removed_chunks} removed"
            )
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Embedding build failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@embeddings_app.command("status")
def embedding_status_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Show vector counts and latest run without source text."""
    try:
        _settings, database, provider = _embedding_runtime(config)
        database.initialize()
        fingerprint = provider.identity.fingerprint
        with database.connect() as connection:
            vector_count = int(
                connection.execute(
                    "SELECT COUNT(*) FROM embedding_vectors WHERE provider_fingerprint=?",
                    (fingerprint,),
                ).fetchone()[0]
            )
            latest = connection.execute(
                """SELECT id,status,scanned_chunks,embedded_chunks,reused_chunks,
                removed_chunks,errors,duration_ms FROM embedding_runs
                WHERE provider_fingerprint=? ORDER BY started_at DESC,id DESC LIMIT 1""",
                (fingerprint,),
            ).fetchone()
        payload = {
            "provider": provider.identity.model_dump(mode="json"),
            "vector_count": vector_count,
            "latest_run": dict(latest) if latest else None,
        }
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(
                f"Provider: {provider.identity.model_id}@{provider.identity.revision}; "
                f"vectors: {vector_count}; latest: {latest['status'] if latest else 'none'}"
            )
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Embedding status failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@embeddings_app.command("rollback")
def rollback_embeddings_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    run_id: Annotated[str | None, typer.Option("--run-id")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Roll back a completed vector-changing embedding run."""
    try:
        settings, database, provider = _embedding_runtime(config)
        result = EmbeddingIndexer(settings, database, provider).rollback(run_id)
        if as_json:
            typer.echo(result.model_dump_json(indent=2))
        else:
            console.print(f"Rolled back embedding run {result.id}")
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Embedding rollback failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@embeddings_app.command("verify-model")
def verify_embedding_model_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Load the configured local model cache-only and verify finite dimensions."""
    try:
        settings, _database, provider = _embedding_runtime(config)
        vector = provider.embed_queries(["offline model verification"])[0]
        payload = {
            "identity": provider.identity.model_dump(mode="json"),
            "vector_dimension": len(vector.values),
            "finite": all(math.isfinite(value) for value in vector.values),
            "local_path_exists": bool(
                settings.embeddings.local_path and settings.embeddings.local_path.is_dir()
            ),
        }
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(
                f"Offline model verified: {provider.identity.model_id}, "
                f"{len(vector.values)} dimensions"
            )
    except (OSError, ValueError, RuntimeError, ImportError) as error:
        console.print(f"[red]Model verification failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@app.command("semantic-search")
def semantic_search_command(
    query: Annotated[str, typer.Argument()],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 10,
    path_filter: Annotated[str | None, typer.Option("--path")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Search local dense vectors with exact cosine ranking and citations."""
    try:
        _settings, database, provider = _embedding_runtime(config)
        results = SemanticSearch(database, provider).search(
            query, limit=limit, path_filter=path_filter
        )
        if as_json:
            typer.echo(json.dumps([item.model_dump(mode="json") for item in results], indent=2))
        else:
            table = Table(title="APOLLO Semantic Search")
            table.add_column("Path")
            table.add_column("Location")
            table.add_column("Cosine", justify="right")
            for item in results:
                location = f"L{item.citation.span.line_start}-{item.citation.span.line_end}"
                table.add_row(item.normalized_path, location, f"{item.cosine_score:.4f}")
            console.print(table)
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Semantic search failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@app.command("hybrid-search")
def hybrid_search_command(
    query: Annotated[str, typer.Argument()],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    limit: Annotated[int, typer.Option("--limit", min=1, max=100)] = 10,
    path_filter: Annotated[str | None, typer.Option("--path")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Fuse independent FTS5 and semantic ranks with weighted RRF."""
    try:
        settings, database, provider = _embedding_runtime(config)
        results = HybridSearch(database, provider, settings.retrieval).search(
            query, limit=limit, path_filter=path_filter
        )
        if as_json:
            typer.echo(json.dumps([item.model_dump(mode="json") for item in results], indent=2))
        else:
            table = Table(title="APOLLO Hybrid Search")
            table.add_column("Path")
            table.add_column("Lexical rank")
            table.add_column("Semantic rank")
            table.add_column("Fused", justify="right")
            for item in results:
                table.add_row(
                    item.normalized_path,
                    str(item.lexical_rank or "-"),
                    str(item.semantic_rank or "-"),
                    f"{item.fused_score:.6f}",
                )
            console.print(table)
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Hybrid search failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@eval_app.command("phase2")
def phase2_evaluation_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    corpus: Annotated[Path, typer.Option("--corpus", exists=True, dir_okay=False)] = Path(
        "evals/public/retrieval-v1.json"
    ),
    k: Annotated[int, typer.Option("--k", min=1, max=100)] = 5,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Compare lexical, semantic, and hybrid retrieval on the public corpus."""
    try:
        settings, database, provider = _embedding_runtime(config)
        report = Phase2RetrievalEvaluator(
            LexicalSearch(database),
            SemanticSearch(database, provider),
            HybridSearch(database, provider, settings.retrieval),
        ).run(corpus, k=k)
        if as_json:
            typer.echo(report.model_dump_json(indent=2))
        else:
            console.print(report.model_dump_json(indent=2))
    except (OSError, ValueError, RuntimeError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Phase 2 evaluation failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("config")
def generation_config_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect redacted generation configuration without loading a model."""
    try:
        settings, _database = _runtime(config)
        generation = settings.generation
        payload = {
            "enabled": generation.enabled,
            "provider": generation.provider,
            "model_id": generation.model_id,
            "publisher": generation.publisher,
            "revision": generation.revision,
            "artifact": generation.artifact,
            "runtime_version": generation.runtime_version,
            "quantization": generation.quantization,
            "device": generation.device,
            "context_tokens": generation.context_tokens,
            "max_output_tokens": generation.max_output_tokens,
            "temperature": generation.temperature,
            "top_p": generation.top_p,
            "seed": generation.seed,
            "retrieval_mode": generation.retrieval_mode,
            "offline": generation.offline,
            "persist_history": generation.persist_history,
            "automatic_downloads": generation.allow_downloads,
            "citation_validation_mandatory": generation.citation_validation_mandatory,
            "disabled_by_marker": (settings.data_path / "generation.disabled").exists(),
        }
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(json.dumps(payload, indent=2, sort_keys=True))
    except (OSError, ValueError) as error:
        console.print(f"[red]Generation configuration failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("status")
def generation_status_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect local model/runtime availability without revealing private paths."""
    try:
        settings, _database = _runtime(config)
        provider = create_generation_provider(
            settings.generation, settings.data_path / "generation-temporary"
        )
        payload = {
            "identity": provider.identity.model_dump(mode="json"),
            "available": provider.is_available(),
            "generation_enabled": settings.generation.enabled
            and not (settings.data_path / "generation.disabled").exists(),
            "offline_required": settings.generation.offline,
        }
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(
                f"Model: {provider.identity.model_id}; available: {payload['available']}; "
                f"generation enabled: {payload['generation_enabled']}"
            )
    except (OSError, ValueError, GenerationError) as error:
        console.print(f"[red]Generation status failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("prepare")
def generation_prepare_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    confirm: Annotated[bool, typer.Option("--yes", help="Confirm the one approved download")],
) -> None:
    """Explicitly download and verify the one approved model and pinned runtime."""
    if not confirm:
        console.print(
            "[red]Preparation requires --yes because it performs an explicit download.[/red]"
        )
        raise typer.Exit(code=2)
    try:
        settings, _database = _runtime(config)
        generation = settings.generation
        if generation.model_path is None or generation.runtime_path is None:
            raise ValueError("generation model_path and runtime_path are required")
        script = Path(__file__).resolve().parents[3] / "scripts" / "prepare_generation_model.py"
        subprocess.run(
            [
                sys.executable,
                str(script),
                "--model-dir",
                str(generation.model_path.parent),
                "--runtime-dir",
                str(generation.runtime_path),
            ],
            check=True,
        )
    except (OSError, ValueError, subprocess.SubprocessError) as error:
        console.print(f"[red]Generation preparation failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("verify")
def generation_verify_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Verify the configured artifact hash and pinned offline runtime."""
    try:
        settings, _database = _runtime(config)
        provider = create_generation_provider(
            settings.generation, settings.data_path / "generation-temporary"
        )
        payload = {
            "identity": provider.identity.model_dump(mode="json"),
            "available": provider.is_available(),
            "integrity_valid": provider.verify_integrity(),
            "offline": settings.generation.offline,
        }
        if as_json:
            typer.echo(json.dumps(payload, indent=2, sort_keys=True))
        else:
            console.print(json.dumps(payload, indent=2, sort_keys=True))
        if not payload["available"] or not payload["integrity_valid"]:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, ValueError, GenerationError) as error:
        console.print(f"[red]Generation verification failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("ask")
def grounded_ask_command(
    query: Annotated[str, typer.Argument()],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    retrieval: Annotated[RetrievalMode | None, typer.Option("--retrieval")] = None,
    mode: Annotated[AnswerMode | None, typer.Option("--mode")] = None,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Answer once from bounded local evidence with mandatory validation."""
    try:
        _settings, _database, _provider, pipeline = _generation_runtime(config, retrieval)
        answer = pipeline.ask(query, retrieval_mode=retrieval, answer_mode=mode)
        if as_json:
            typer.echo(answer.model_dump_json(indent=2))
        else:
            console.print(answer.answer_text)
            for index, citation in enumerate(answer.citations, start=1):
                console.print(
                    f"[{index}] {citation.normalized_path} "
                    f"L{citation.span.line_start}-{citation.span.line_end}"
                )
        if answer.validation.status == ValidationStatus.INVALID:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, ValueError, GenerationError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Grounded answer failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("evidence")
def generation_evidence_command(
    query: Annotated[str, typer.Argument()],
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    retrieval: Annotated[RetrievalMode | None, typer.Option("--retrieval")] = None,
    show_content: Annotated[
        bool, typer.Option("--show-content", help="Explicitly display private evidence text")
    ] = False,
    as_json: Annotated[bool, typer.Option("--json")] = False,
) -> None:
    """Inspect evidence metadata; content requires the explicit disclosure flag."""
    try:
        settings, database = _runtime(config)
        generation_provider = create_generation_provider(
            settings.generation, settings.data_path / "generation-temporary"
        )
        selected_mode = retrieval or RetrievalMode(settings.generation.retrieval_mode)
        embedding_provider = (
            create_embedding_provider(settings.embeddings)
            if settings.embeddings.provider != "none"
            else None
        )
        builder = EvidenceBuilder(
            database,
            LexicalSearch(database),
            SemanticSearch(database, embedding_provider) if embedding_provider else None,
            HybridSearch(database, embedding_provider, settings.retrieval)
            if embedding_provider
            else None,
            generation_provider,
            settings.generation,
        )
        package = builder.build(query, selected_mode)
        payload = package.model_dump(mode="json")
        if not show_content:
            for item in payload["items"]:
                item["text"] = "[redacted; pass --show-content]"
        if as_json:
            typer.echo(json.dumps(payload, indent=2))
        else:
            console.print(json.dumps(payload, indent=2))
    except (OSError, ValueError, GenerationError, sqlite3.DatabaseError) as error:
        console.print(f"[red]Evidence inspection failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("validate-answer")
def validate_generated_answer_command(
    answer_file: Annotated[Path, typer.Option("--answer", exists=True, dir_okay=False)],
    evidence_file: Annotated[Path, typer.Option("--evidence", exists=True, dir_okay=False)],
    minimum_overlap: Annotated[float, typer.Option("--minimum-overlap", min=0, max=1)] = 0.2,
) -> None:
    """Validate a saved synthetic structured answer against its evidence package."""
    try:
        answer = StructuredAnswer.model_validate_json(answer_file.read_text(encoding="utf-8"))
        evidence = EvidencePackage.model_validate_json(evidence_file.read_text(encoding="utf-8"))
        report, _claims, _contradictions = AnswerValidator(minimum_overlap).validate(
            answer, evidence
        )
        typer.echo(report.model_dump_json(indent=2))
        if report.status == ValidationStatus.INVALID:
            raise typer.Exit(code=2)
    except typer.Exit:
        raise
    except (OSError, ValueError) as error:
        console.print(f"[red]Saved-answer validation failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("disable")
def disable_generation_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Immediately switch to retrieval-only operation without changing indexes or vault."""
    try:
        settings, _database = _runtime(config)
        settings.data_path.mkdir(parents=True, exist_ok=True)
        marker = settings.data_path / "generation.disabled"
        marker.write_text("retrieval-only\n", encoding="utf-8", newline="\n")
        console.print("Generation disabled; lexical, semantic, and hybrid retrieval are unchanged.")
    except OSError as error:
        console.print(f"[red]Generation disable failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("enable")
def enable_generation_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
) -> None:
    """Remove the local retrieval-only marker; configuration must still enable generation."""
    try:
        settings, _database = _runtime(config)
        (settings.data_path / "generation.disabled").unlink(missing_ok=True)
        console.print("Local generation disable marker removed.")
    except OSError as error:
        console.print(f"[red]Generation enable failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("clean-artifacts")
def clean_generation_artifacts_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    confirm: Annotated[bool, typer.Option("--yes")],
) -> None:
    """Explicitly remove generated local evaluation/history artifacts, never indexes."""
    if not confirm:
        raise typer.Exit(code=2)
    try:
        settings, _database = _runtime(config)
        root = (settings.data_path / "generation-artifacts").resolve()
        data_root = settings.data_path.resolve()
        if not root.is_relative_to(data_root) or root == data_root:
            raise ValueError("unsafe generation artifact path")
        if root.exists():
            for path in sorted(root.rglob("*"), reverse=True):
                if path.is_file():
                    path.unlink()
                elif path.is_dir():
                    path.rmdir()
            root.rmdir()
        console.print("Generated local artifacts removed; indexes and vault were not touched.")
    except (OSError, ValueError) as error:
        console.print(f"[red]Artifact cleanup failed:[/red] {error}")
        raise typer.Exit(code=1) from error


@generation_app.command("remove-model")
def remove_generation_model_command(
    config: Annotated[Path, typer.Option("--config", exists=True, dir_okay=False)],
    confirm: Annotated[bool, typer.Option("--yes")],
) -> None:
    """Explicitly remove only the configured approved generation artifact."""
    if not confirm:
        raise typer.Exit(code=2)
    try:
        settings, _database = _runtime(config)
        model = settings.generation.model_path
        if model is None or model.name != settings.generation.artifact:
            raise ValueError("configured model path does not match the pinned artifact")
        model.unlink(missing_ok=True)
        console.print("Configured generation model removed; retrieval indexes remain available.")
    except (OSError, ValueError) as error:
        console.print(f"[red]Model removal failed:[/red] {error}")
        raise typer.Exit(code=1) from error


if __name__ == "__main__":
    app()
