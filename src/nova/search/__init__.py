"""Nova Autonomous Search, Citation Crawling & Deep Research Synthesis Module."""

from nova.search.providers import (
    DuckDuckGoSearchProvider,
    MockSearchProvider,
    RateLimitExceededError,
    SafeSearchLevel,
    SearchEngineManager,
    SearchEngineProvider,
    SearchEngineType,
    SearchProviderError,
    SearchQuery,
    SearchResult,
    SearXNGSearchProvider,
)
from nova.search.crawler import (
    CitationGraph,
    CitationLink,
    CitationNode,
    CitationType,
    RecursiveCitationCrawler,
)
from nova.search.synthesizer import (
    ConsensusPoint,
    DiscrepancyItem,
    DossierSection,
    MultiDocumentResearchSynthesizer,
    ResearchDossier,
    SourceCitation,
)

__all__ = [
    # Providers
    "SearchEngineType",
    "SafeSearchLevel",
    "SearchQuery",
    "SearchResult",
    "SearchEngineProvider",
    "DuckDuckGoSearchProvider",
    "SearXNGSearchProvider",
    "MockSearchProvider",
    "SearchEngineManager",
    "SearchProviderError",
    "RateLimitExceededError",
    # Crawler
    "CitationType",
    "CitationNode",
    "CitationLink",
    "CitationGraph",
    "RecursiveCitationCrawler",
    # Synthesizer
    "SourceCitation",
    "DossierSection",
    "ConsensusPoint",
    "DiscrepancyItem",
    "ResearchDossier",
    "MultiDocumentResearchSynthesizer",
]
