from app.domain.enums import RequestStatus as S

ALLOWED: dict[S | None, frozenset[S]] = {
    None: frozenset({S.PROCESSING}),  # a new request
    S.PROCESSING: frozenset({S.NEEDS_INFO, S.PENDING_APPROVAL, S.FAILED}),
    S.NEEDS_INFO: frozenset({S.PROCESSING}),
    S.PENDING_APPROVAL: frozenset({S.APPROVED, S.REJECTED}),
    S.APPROVED: frozenset(),
    S.REJECTED: frozenset(),
    S.FAILED: frozenset(),
}


class InvalidTransition(Exception):
    def __init__(self, current: S | None, target: S) -> None:
        self.message = f"A request cannot go from {current or 'new'} to {target}."
        super().__init__(self.message)


def check_transition(current: S | None, target: S) -> None:
    if target not in ALLOWED[current]:
        raise InvalidTransition(current, target)
