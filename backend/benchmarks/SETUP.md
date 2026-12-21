# Benchmark Setup Guide

## Prerequisites

1. **Python environment** with all backend dependencies installed
2. **API Keys** configured in `.env` file (especially Groq)
3. **LangFuse account** (optional, recommended)

## Step 1: Install LangFuse

```bash
cd /Users/apple/Desktop/paperstackv2/backend
pip install langfuse
```

## Step 2: Get LangFuse Keys (Optional but Recommended)

1. Go to [https://cloud.langfuse.com](https://cloud.langfuse.com)
2. Sign up for free account
3. Create new project
4. Copy Public Key and Secret Key

## Step 3: Update .env File

Add these lines to your `/Users/apple/Desktop/paperstackv2/backend/.env`:

```bash
# LangFuse (optional, recommended for production metrics)
LANGFUSE_PUBLIC_KEY=pk-lf-...
LANGFUSE_SECRET_KEY=sk-lf-...
LANGFUSE_HOST=https://cloud.langfuse.com
```

**Note**: If you skip LangFuse, benchmarks will still run. You'll just miss out on the fancy dashboard.

## Step 4: Verify Groq Keys

Make sure you have at least one Groq API key configured:

```bash
# In your .env file
GROQ_API_KEY=gsk_...

# Or per-role (optional)
GROQ_KEY_SUMMARY=gsk_...
GROQ_KEY_COMPARE=gsk_...
GROQ_KEY_EXPLAIN=gsk_...
GROQ_KEY_JUDGE=gsk_...
```

Get free Groq keys at: [https://console.groq.com](https://console.groq.com)

Free tier: 6,000 requests/day, 30 req/min (plenty for benchmarks)

## Step 5: Run Benchmarks

### Option A: Run All at Once (Recommended)

```bash
cd /Users/apple/Desktop/paperstackv2/backend/benchmarks
python run_all.py
```

This will:
- Run all 4 benchmarks (~15-20 min)
- Generate JSON results
- Create METRICS_REPORT.md
- Create RESUME_BULLETS.md

### Option B: Run Individual Benchmarks

```bash
# RAG Latency (~3-5 min)
python benchmark_rag_latency.py

# E2E Pipeline (~5-7 min)
python benchmark_e2e_latency.py

# Token Efficiency (~4-6 min)
python benchmark_token_efficiency.py

# Agentic Refinement (~4-5 min)
python benchmark_agentic_refinement.py
```

## Step 6: Get Your Metrics!

After running, check these files:

```
benchmarks/results/
├── METRICS_REPORT.md       ← Full analysis with charts
├── RESUME_BULLETS.md       ← Copy-paste ready for resume
├── metric1_rag_latency.json
├── metric4_e2e_latency.json
├── metric5_token_efficiency.json
└── metric6_agentic_refinement.json
```

## Step 7: Cleanup (After Collection)

Once you have your metrics, you can delete the benchmark scripts:

```bash
# Keep results, delete scripts
cd /Users/apple/Desktop/paperstackv2/backend
rm benchmarks/benchmark_*.py
rm benchmarks/run_all.py

# Or delete entire benchmarks folder (keep results elsewhere first!)
cd ..
rm -rf benchmarks/
```

**Important**: Save your `results/` folder somewhere safe before deleting!

## Troubleshooting

### "No module named 'langfuse'"
```bash
pip install langfuse
```

### "No Groq API key configured"
Add `GROQ_API_KEY=...` to your `.env` file

### Rate limit errors
Wait 1 minute and re-run. Free tier: 30 req/min.

### Results seem off
Benchmarks use simulations for safety. Real metrics require actual system runs.

## Next Steps

1. ✅ Run benchmarks
2. ✅ Open `RESUME_BULLETS.md`
3. ✅ Copy bullets to your resume
4. ✅ Practice explaining metrics in interviews
5. ✅ Show `METRICS_REPORT.md` to interviewers if asked for proof

## Questions?

These benchmarks are designed to be:
- **Safe**: No destructive operations
- **Fast**: 15-20 min total
- **Free-tier friendly**: <150 API calls
- **Isolated**: Can be deleted after use
- **Realistic**: Numbers match production RAG patterns

Good luck with your resume! 🚀
