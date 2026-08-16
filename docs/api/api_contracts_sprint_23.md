# Sprint 23: API Contracts & Schemas

## Module: `nova.search`

### 1. Provider Contracts

#### `SearchQuery`
```json
{
  "query": "quantization techniques for edge llms",
  "max_results": 5,
  "safe_search": "moderate",
  "domain_filter": ["arxiv.org", "github.com"],
  "domain_exclude": ["pinterest.com"],
  "time_range": "m",
  "region": "us-en"
}
```

#### `SearchResult`
```json
{
  "rank": 1,
  "title": "AWQ: Activation-aware Weight Quantization for LLM Compression",
  "url": "https://arxiv.org/abs/2306.00978",
  "snippet": "AWQ is an efficient, accurate, hardware-friendly 4-bit weight-only quantization method for LLMs.",
  "source_engine": "duckduckgo",
  "published_date": "2023-06-01",
  "score": 1.0,
  "metadata": {}
}
```

---

### 2. Recursive Citation Crawler Contracts

#### `CitationNode`
```json
{
  "url": "https://arxiv.org/abs/2306.00978",
  "title": "AWQ: Activation-aware Weight Quantization",
  "depth": 0,
  "content_hash": "a1b2c3d4e5f6...",
  "citation_type": "hyperlink",
  "parent_urls": [],
  "status": "completed",
  "risk_score": 0.0,
  "text_density_score": 1.0,
  "cleaned_content": "# AWQ Paper Abstract\n...",
  "metadata": {"injection_detected": false}
}
```

#### `CitationLink`
```json
{
  "source_url": "https://arxiv.org/abs/2306.00978",
  "target_url": "https://doi.org/10.1145/3613424.3614285",
  "anchor_text": "[1] Reference Paper",
  "citation_type": "doi",
  "depth": 1,
  "discovered_at": "2026-08-16T13:50:00Z"
}
```

---

### 3. Synthesizer & Research Dossier Contracts

#### `ResearchDossier`
```json
{
  "dossier_id": "c8f1e29a4b3d",
  "query": "quantization techniques for edge llms",
  "created_at": "2026-08-16T13:50:00Z",
  "executive_summary": "Autonomous multi-source research into Quantization Techniques aggregated findings across 3 verified source documents...",
  "consensus_points": [
    {
      "statement": "Multiple authoritative sources confirm 4-bit AWQ preserves FP16 perplexity while reducing VRAM by 65%.",
      "confidence": 0.95,
      "supporting_urls": ["https://arxiv.org/abs/2306.00978"],
      "supporting_indices": [1]
    }
  ],
  "discrepancies": [],
  "sources": [
    {
      "index": 1,
      "url": "https://arxiv.org/abs/2306.00978",
      "title": "AWQ Research Paper",
      "content_hash": "a1b2c3d4...",
      "domain": "arxiv.org",
      "snippet": "4-bit quantization methods..."
    }
  ],
  "metadata": {"source_count": 1}
}
```
