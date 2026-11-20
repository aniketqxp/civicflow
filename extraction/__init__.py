"""CivicFlow AI extraction. Public entry point:

    from extraction import extract
    result = extract("imgs/img1.png")            # ExtractionResult
    result.to_dict()                              # JSON for the rules engine
"""
from .adi import EXTRACTORS
from .schema import ExtractionResult, TicketLine, Field, validate

DEFAULT_EXTRACTOR = "adi-layout"


def extract(ticket_path, extractor: str = DEFAULT_EXTRACTOR, raw_dir="runs/raw") -> ExtractionResult:
    return EXTRACTORS[extractor]().extract(ticket_path, raw_dir=raw_dir)
