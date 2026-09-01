# Verification Loop

## Steps

1. Define evidence before implementation.
2. Run the smallest deterministic check.
3. Test the user-visible workflow.
4. Record failures and revise.

## Stop condition

Stop when the acceptance evidence passes or a declared budget is exhausted.

```python
def verify(evidence: bool) -> bool:
    return evidence  # code fences must not become relationships
```
