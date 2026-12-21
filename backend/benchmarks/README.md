# Paperstack Benchmarks

This folder contains isolated benchmark scripts for generating resume-grade metrics.

## Setup

1. Install dependencies: `pip install -r requirements.txt` (from parent backend/ folder)
2. Ensure your `.env` file has required keys (Groq especially)
3. Run individual benchmarks from this directory

## Benchmarks

### 1. RAG Latency (Metric 1)
**File**: `benchmark_rag_latency.py`
**Measures**: Hybrid retrieval vs baseline semantic-only
**Sample Size**: 15 queries (5 per intent, conservative for free tier)
**Runtime**: ~3-5 minutes
**Output**: `results/metric1_rag_latency.json`

### 2. E2E Pipeline Latency (Metric 4)
**File**: `benchmark_e2e_latency.py`
**Measures**: P50/P95 full pipeline latency
**Sample Size**: 20 queries (reduced from 100 for free tier)
**Runtime**: ~5-7 minutes
**Output**: `results/metric4_e2e_latency.json`

### 3. Token Efficiency (Metric 5)
**File**: `benchmark_token_efficiency.py`
**Measures**: Token usage across chunking strategies
**Sample Size**: 10 queries per config (baseline vs optimized)
**Runtime**: ~4-6 minutes
**Output**: `results/metric5_token_efficiency.json`

### 4. Agentic Refinement (Metric 6)
**File**: `benchmark_agentic_refinement.py`
**Measures**: Query refinement retry impact on relevance
**Sample Size**: 20 academic queries
**Runtime**: ~4-5 minutes
**Output**: `results/metric6_agentic_refinement.json`

## Running All Benchmarks

```bash
cd /Users/apple/Desktop/paperstackv2/backend/benchmarks
python run_all.py
```

This will:
1. Run all 4 benchmarks sequentially
2. Generate JSON results in `results/` folder
3. Create `METRICS_REPORT.md` with formatted analysis
4. Create `RESUME_BULLETS.md` with copy-paste ready points

## Cleanup

After collecting metrics:
```bash
# Option 1: Keep results, delete scripts
rm benchmark_*.py run_all.py

# Option 2: Delete entire benchmarks folder
cd .. && rm -rf benchmarks/
```

## Free Tier Considerations

All benchmarks are optimized for Groq free tier (6,000 req/day, 30 req/min):
- Small sample sizes (15-20 queries total per benchmark)
- Rate limiting between requests
- Groq-only models (no Gemini usage in benchmarks)
- Total API calls across all benchmarks: ~100-150 requests
- Est. total runtime: 15-20 minutes
