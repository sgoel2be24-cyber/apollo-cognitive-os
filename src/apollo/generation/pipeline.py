"""Bounded single-answer grounded generation pipeline."""

from __future__ import annotations

import time

from apollo.core.config import GenerationSettings
from apollo.generation.conflicts import detect_conflict_pairs
from apollo.generation.evidence import PROMPT_VERSION, EvidenceBuilder, normalize_query
from apollo.generation.models import (
    AnswerMode,
    AnswerStatus,
    EvidencePackage,
    GenerationControls,
    GroundedAnswer,
    GroundedClaim,
    RetrievalMode,
    StructuredAnswer,
    ValidationIssue,
    ValidationReport,
    ValidationStatus,
)
from apollo.generation.prompt import GroundedPromptBuilder
from apollo.generation.provider import GenerationError, GenerationProvider
from apollo.generation.validation import AnswerValidator

PIPELINE_VERSION = "grounded-pipeline-v1"


class GroundedAnswerPipeline:
    def __init__(
        self,
        provider: GenerationProvider,
        evidence_builder: EvidenceBuilder,
        settings: GenerationSettings,
    ) -> None:
        self.provider = provider
        self.evidence_builder = evidence_builder
        self.settings = settings
        self.prompt_builder = GroundedPromptBuilder()
        self.validator = AnswerValidator(settings.minimum_claim_support_overlap)

    def ask(
        self,
        query: str,
        *,
        retrieval_mode: RetrievalMode | None = None,
        answer_mode: AnswerMode | None = None,
    ) -> GroundedAnswer:
        started = time.perf_counter()
        normalized = normalize_query(query)
        if not normalized:
            raise ValueError("query must not be empty")
        mode = retrieval_mode or RetrievalMode(self.settings.retrieval_mode)
        presentation = answer_mode or AnswerMode(self.settings.answer_mode)
        package = self.evidence_builder.build(query, mode)
        if not package.items:
            return self._insufficient(
                query, normalized, mode, started, "No relevant evidence found."
            )
        if presentation == AnswerMode.EVIDENCE_ONLY:
            return self._evidence_only(package, started)
        controls = self._controls()
        schema = self.prompt_builder.schema()
        repair_attempts = 0
        prompt = self.prompt_builder.build(package, presentation)
        generation = None
        parsed: StructuredAnswer | None = None
        report: ValidationReport | None = None
        claims: list[GroundedClaim] = []
        contradictions = []
        while True:
            try:
                generation = self.provider.generate(prompt, controls, schema)
                parsed = self.validator.parse(generation.text)
                report, claims, contradictions = self.validator.validate(parsed, package)
                report = self._require_detected_conflicts(report, parsed, package)
            except ValueError as error:
                report = self.validator.invalid_parse_report(str(error))
            except GenerationError:
                return self._failed(
                    query,
                    normalized,
                    mode,
                    started,
                    AnswerStatus.GENERATION_FAILED,
                    "The local generation provider failed safely.",
                )
            if report.status == ValidationStatus.VALID:
                break
            if (
                not self.settings.repair_enabled
                or repair_attempts >= self.settings.max_repair_attempts
            ):
                return self._validation_failed(
                    package, report, generation, controls, started, repair_attempts
                )
            repair_attempts += 1
            prompt = self.prompt_builder.build(
                package,
                presentation,
                repair_issues=[issue.code for issue in report.issues],
            )

        assert parsed is not None and report is not None and generation is not None
        citation_by_id = {item.id: item.citation for item in package.items}
        citation_ids = list(
            dict.fromkeys(identifier for claim in claims for identifier in claim.evidence_ids)
        )
        return GroundedAnswer(
            original_query=query,
            normalized_query=normalized,
            status=parsed.status,
            answer_text=self._render(parsed, claims),
            claims=claims,
            citations=[citation_by_id[identifier] for identifier in citation_ids],
            retrieval_mode=mode,
            retrieved_evidence_ids=[item.id for item in package.items],
            warnings=["Some candidate evidence was omitted by the context budget."]
            if package.omitted_evidence_ids
            else [],
            contradictions=contradictions,
            insufficient_evidence_reason=parsed.insufficient_evidence_reason,
            model_identity=generation.identity,
            generation_controls=controls,
            validation=report,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=generation.input_tokens,
            output_tokens=generation.output_tokens,
            prompt_version=PROMPT_VERSION,
            pipeline_version=PIPELINE_VERSION,
            repair_attempts=repair_attempts,
        )

    def _controls(self) -> GenerationControls:
        return GenerationControls(
            temperature=self.settings.temperature,
            top_p=self.settings.top_p,
            seed=self.settings.seed,
            max_output_tokens=self.settings.max_output_tokens,
            stop_sequences=self.settings.stop_sequences,
            timeout_seconds=self.settings.timeout_seconds,
            structured=True,
        )

    @staticmethod
    def _valid_empty_report() -> ValidationReport:
        return ValidationReport(
            status=ValidationStatus.VALID,
            schema_valid=True,
            citation_identifiers_valid=True,
            citations_structurally_valid=True,
            paths_valid=True,
            claim_citation_coverage=1,
            supported_claim_rate=1,
            unsupported_claim_rate=0,
            forbidden_action_detected=False,
            absolute_path_detected=False,
            issues=[],
        )

    def _insufficient(
        self,
        query: str,
        normalized: str,
        mode: RetrievalMode,
        started: float,
        reason: str,
    ) -> GroundedAnswer:
        return GroundedAnswer(
            original_query=query,
            normalized_query=normalized,
            status=AnswerStatus.INSUFFICIENT_EVIDENCE,
            answer_text=(
                "The indexed vault does not currently provide enough evidence to answer this "
                "question. Add a note that directly records the requested information."
            ),
            claims=[],
            citations=[],
            retrieval_mode=mode,
            retrieved_evidence_ids=[],
            warnings=[],
            contradictions=[],
            insufficient_evidence_reason=reason,
            model_identity=None,
            generation_controls=None,
            validation=self._valid_empty_report(),
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=0,
            output_tokens=0,
            prompt_version=PROMPT_VERSION,
            pipeline_version=PIPELINE_VERSION,
            repair_attempts=0,
        )

    def _evidence_only(self, package: EvidencePackage, started: float) -> GroundedAnswer:
        claims = [
            GroundedClaim(
                text=item.text,
                evidence_ids=[item.id],
                citations=[item.citation],
                uncertainty=None,
                lexical_support=1,
            )
            for item in package.items
        ]
        answer = "\n".join(f"- {claim.text} [{claim.evidence_ids[0]}]" for claim in claims)
        return GroundedAnswer(
            original_query=package.query,
            normalized_query=package.normalized_query,
            status=AnswerStatus.ANSWERED,
            answer_text=answer,
            claims=claims,
            citations=[item.citation for item in package.items],
            retrieval_mode=package.retrieval_mode,
            retrieved_evidence_ids=[item.id for item in package.items],
            warnings=["Evidence-only mode performs no model synthesis."],
            contradictions=[],
            insufficient_evidence_reason=None,
            model_identity=None,
            generation_controls=None,
            validation=self._valid_empty_report(),
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=0,
            output_tokens=0,
            prompt_version=PROMPT_VERSION,
            pipeline_version=PIPELINE_VERSION,
            repair_attempts=0,
        )

    def _failed(
        self,
        query: str,
        normalized: str,
        mode: RetrievalMode,
        started: float,
        status: AnswerStatus,
        warning: str,
    ) -> GroundedAnswer:
        report = self.validator.invalid_parse_report(warning)
        return GroundedAnswer(
            original_query=query,
            normalized_query=normalized,
            status=status,
            answer_text="Grounded answer generation failed safely; retrieval remains available.",
            claims=[],
            citations=[],
            retrieval_mode=mode,
            retrieved_evidence_ids=[],
            warnings=[warning],
            contradictions=[],
            insufficient_evidence_reason=None,
            model_identity=self.provider.identity,
            generation_controls=self._controls(),
            validation=report,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=0,
            output_tokens=0,
            prompt_version=PROMPT_VERSION,
            pipeline_version=PIPELINE_VERSION,
            repair_attempts=0,
        )

    def _validation_failed(
        self,
        package: EvidencePackage,
        report: ValidationReport,
        generation: object,
        controls: GenerationControls,
        started: float,
        repairs: int,
    ) -> GroundedAnswer:
        input_tokens = getattr(generation, "input_tokens", 0)
        output_tokens = getattr(generation, "output_tokens", 0)
        return GroundedAnswer(
            original_query=package.query,
            normalized_query=package.normalized_query,
            status=AnswerStatus.VALIDATION_FAILED,
            answer_text=(
                "The generated answer could not be grounded safely. Use evidence-only mode."
            ),
            claims=[],
            citations=[],
            retrieval_mode=package.retrieval_mode,
            retrieved_evidence_ids=[item.id for item in package.items],
            warnings=[issue.code for issue in report.issues],
            contradictions=[],
            insufficient_evidence_reason=None,
            model_identity=self.provider.identity,
            generation_controls=controls,
            validation=report,
            latency_ms=int((time.perf_counter() - started) * 1000),
            input_tokens=int(input_tokens),
            output_tokens=int(output_tokens),
            prompt_version=PROMPT_VERSION,
            pipeline_version=PIPELINE_VERSION,
            repair_attempts=repairs,
        )

    @staticmethod
    def _require_detected_conflicts(
        report: ValidationReport, answer: StructuredAnswer, package: EvidencePackage
    ) -> ValidationReport:
        detected = detect_conflict_pairs(package)
        if not detected or answer.status == AnswerStatus.CONFLICTING_EVIDENCE:
            return report
        return report.model_copy(
            update={
                "status": ValidationStatus.INVALID,
                "issues": [
                    *report.issues,
                    ValidationIssue(
                        code="undisclosed_detected_conflict",
                        message="separate evidence records contain a deterministic conflict signal",
                    ),
                ],
            }
        )

    @staticmethod
    def _render(answer: StructuredAnswer, claims: list[GroundedClaim]) -> str:
        lines = [answer.summary.strip()]
        for claim in claims:
            labels = ", ".join(claim.evidence_ids)
            lines.append(f"- {claim.text.strip()} [{labels}]")
        if answer.insufficient_evidence_reason:
            lines.append(f"Evidence gap: {answer.insufficient_evidence_reason}")
        return "\n".join(line for line in lines if line)
