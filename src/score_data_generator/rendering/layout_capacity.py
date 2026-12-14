"""Exact finalizer provenance for explicitly selected page-fit recovery."""
class PageCapacityRejected(ValueError):
    reason_code = 'TEXT_LANES_PAGE_CAPACITY'

    def __init__(self):
        super().__init__(self.reason_code)
