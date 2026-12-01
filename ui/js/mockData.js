// mockData.js - Static mock database for offline/fallback testing

export const MOCK_STATS = {
  last_cycle_at: new Date(Date.now() - 45 * 60 * 1000).toISOString(), // 45 mins ago
  items_24h: 18,
  by_source: {
    hackernews: 6,
    github_trending: 5,
    rss: 4,
    youtube: 0,
    web_search: 3
  }
};

export const MOCK_FEED = [
  {
    id: "feed-item-1",
    title: "Anthropic Releases Model Context Protocol (MCP) SDK v2.1 with Native Python Async Support",
    url: "https://github.com/modelcontextprotocol/python-sdk/releases/tag/v2.1.0",
    source: "github_trending",
    collected_at: new Date(Date.now() - 15 * 60 * 1000).toISOString(), // 15 mins ago
    relevance_score: 9,
    relevance_reasons: [
      "braian:multi-agent,ai agent",
      "infra_comune:claude code,model context protocol"
    ],
    summary: "Anthropic has updated the Model Context Protocol (MCP) Python SDK, introducing optimized asynchronous connections, reduced serialization latency, and full compatibility with python-asyncio. This update significantly simplifies tool definition for developer agents.",
    deep_status: "done",
    deep_reason: "Successfully parsed markdown and extracted details.",
    deep_transient: false
  },
  {
    id: "feed-item-2",
    title: "FastAPI 0.111.0 introducing native SQLModel integrations and background tasks speedup",
    url: "https://fastapi.tiangolo.com/release-notes/#0.111.0",
    source: "rss:FastAPI Blog",
    collected_at: new Date(Date.now() - 1.5 * 60 * 60 * 1000).toISOString(), // 1.5 hours ago
    relevance_score: 7,
    relevance_reasons: [
      "infra_comune:fastapi",
      "polypulse:news aggregation"
    ],
    summary: "FastAPI v0.111.0 streamlines integration with SQLModel and implements an optimized Event Loop wrapper that speeds up background tasks by 25%. This is directly beneficial for long-running batch ingestion processes.",
    deep_status: "pending",
    deep_reason: null,
    deep_transient: false
  },
  {
    id: "feed-item-3",
    title: "Show HN: SQLite WAL2 mode support in Python-packaged SQLite builds",
    url: "https://news.ycombinator.com/item?id=49281230",
    source: "hackernews",
    collected_at: new Date(Date.now() - 3 * 60 * 60 * 1000).toISOString(), // 3 hours ago
    relevance_score: 8,
    relevance_reasons: [
      "infra_comune:sqlite",
      "incentio:supabase"
    ],
    summary: "A community package compilation enables WAL2 (Write-Ahead Logging 2) in Python's standard sqlite3 module without manual C compilation. It resolves lock contention during heavy parallel writes.",
    deep_status: "unavailable",
    deep_reason: "Connection timed out during fetching raw content.",
    deep_transient: true
  },
  {
    id: "feed-item-4",
    title: "Vercel announces direct deployment logs streaming via OpenTelemetry",
    url: "https://vercel.com/blog/direct-deployment-logs-opentelemetry",
    source: "rss:Vercel Blog",
    collected_at: new Date(Date.now() - 6 * 60 * 60 * 1000).toISOString(), // 6 hours ago
    relevance_score: 5,
    relevance_reasons: [
      "gtm:lead gen,outreach",
      "infra_comune:vercel"
    ],
    summary: "Vercel has integrated native OpenTelemetry exporters into their runtime environment, allowing developers to pipe serverless functions and edge log streams directly to custom monitoring backends.",
    deep_status: "unavailable",
    deep_reason: "Failed to download webpage after multiple attempts.\nReason: 403 Forbidden - Cloudflare anti-bot verification page encountered on Vercel Blog.",
    deep_transient: false
  },
  {
    id: "feed-item-5",
    title: "Understanding SQLite locking state machine and transaction isolation levels",
    url: "https://sqlite.org/lockingv3.html",
    source: "web_search",
    collected_at: new Date(Date.now() - 10 * 60 * 60 * 1000).toISOString(), // 10 hours ago
    relevance_score: 6,
    relevance_reasons: [
      "infra_comune:sqlite",
      "polypulse:news aggregation"
    ],
    summary: "An in-depth reference document detailing the transition of SQLite databases through UNLOCKED, SHARED, RESERVED, PENDING, and EXCLUSIVE states, explaining how PRAGMA busy_timeout handles queueing.",
    deep_status: "excluded",
    deep_reason: "Contenuto non rilevante per i target definiti (troppo generico o didattico).",
    deep_transient: false
  },
  {
    id: "feed-item-6",
    title: "AI Agent Orchestration: Why Directed Acyclic Graphs (DAGs) are replacing raw LLM chains",
    url: "https://github.com/trending/ai-orchestration-dags",
    source: "github_trending",
    collected_at: new Date(Date.now() - 12 * 60 * 60 * 1000).toISOString(), // 12 hours ago
    relevance_score: 9,
    relevance_reasons: [
      "braian:multi-agent,ai agent",
      "incentio:next.js"
    ],
    summary: "Industry consensus is shifting away from free-form agentic loops towards rigid state machines and DAGs. By introducing validation gates at each step, teams achieve predictable outcomes in complex production pipelines.",
    deep_status: "done",
    deep_reason: "Successfully parsed markdown and extracted details.",
    deep_transient: false
  },
  {
    id: "feed-item-7",
    title: "Hacker News: Will WebLLM become the default standard for local in-browser inference?",
    url: "https://news.ycombinator.com/item?id=49275091",
    source: "hackernews",
    collected_at: new Date(Date.now() - 18 * 60 * 60 * 1000).toISOString(), // 18 hours ago
    relevance_score: 4,
    relevance_reasons: [
      "gtm:site generator",
      "braian:ai agent"
    ],
    summary: "A community discussion on browser-side WebGPU acceleration. The consensus highlights that while latency is improved for tiny models, initial model download sizes (2GB+) remain prohibitive for casual landing page visits.",
    deep_status: null,
    deep_reason: null,
    deep_transient: false
  },
  {
    id: "feed-item-8",
    title: "SQLite 3.46 Release: Enhancements to JSONB function family and performance metrics",
    url: "https://sqlite.org/changes.html",
    source: "web_search",
    collected_at: new Date(Date.now() - 22 * 60 * 60 * 1000).toISOString(), // 22 hours ago
    relevance_score: 8,
    relevance_reasons: [
      "infra_comune:sqlite",
      "polypulse:news aggregation"
    ],
    summary: "SQLite 3.46 introduces optimized binary JSON (JSONB) manipulation routines, reducing parsed memory overhead by 30%. This improves document retrieval times when scanning raw API payloads stored in text columns.",
    deep_status: "done",
    deep_reason: "Successfully analyzed database release notes.",
    deep_transient: false
  }
];

export function mockAsk(question, itemIds = []) {
  const lowercaseQuestion = question.toLowerCase();
  
  // Custom response logic depending on keyword searches or specific items anchored
  if (itemIds && itemIds.length > 0) {
    const anchoredTitles = MOCK_FEED
      .filter(item => itemIds.includes(item.id))
      .map(item => `"${item.title}"`);
    
    return {
      answer: `Analyzing the specific request regarding: ${anchoredTitles.join(', ')}.

Based on the provided document contexts:
1. The source data shows a clear shift towards deterministic DAG structures (specifically outlined in the AI Orchestration analysis) rather than raw LLM chains to avoid state divergence.
2. The concurrency issues highlighted in SQLite are alleviated by switching to WAL or WAL2 modes, allowing simultaneous reads and avoiding locking bottlenecks.
3. Model Context Protocol (MCP) integrations in BRAIAN will benefit from the async optimizations in SDK v2.1, reducing overhead in multi-agent tool execution cycles.`,
      sources: itemIds
    };
  }

  if (lowercaseQuestion.includes("sqlite") || lowercaseQuestion.includes("db") || lowercaseQuestion.includes("locking")) {
    return {
      answer: `The system databases (PolyPulse, Incentio) use SQLite. According to the collected items, managing concurrent writes under high load requires specific configurations:
- **WAL Mode**: Setting PRAGMA journal_mode=WAL is crucial for thread safety.
- **Lock Contention**: The recent writeup on SQLite locking states explains how transactions shift from SHARED to EXCLUSIVE. Using WAL2 mode allows simultaneous read/write cycles, removing lock wait states entirely.
- **Performance**: SQLite 3.46 introduces binary JSON (JSONB) enhancements, improving retrieval efficiency for unstructured payload cache columns.`,
      sources: ["feed-item-3", "feed-item-5", "feed-item-8"]
    };
  }

  if (lowercaseQuestion.includes("mcp") || lowercaseQuestion.includes("agent") || lowercaseQuestion.includes("braian")) {
    return {
      answer: `Regarding multi-agent orchestration (relevant to BRAIAN):
- **Orchestration Architecture**: Recent trends show directed acyclic graphs (DAGs) replacing chaotic loop chains to enforce reliability in workflows.
- **Protocol standards**: Anthropic released Model Context Protocol (MCP) SDK v2.1 with native Python async support, optimizing asynchronous tool calls which are heavy in multi-agent routing.`,
      sources: ["feed-item-1", "feed-item-6"]
    };
  }

  // Generic editorial response
  return {
    answer: `Analysis of collected tech feed items:
- **Infrastructure**: FastAPI v0.111.0 introduces optimizations for event loops, resolving minor lag in background schedulers. Direct deployment logs streaming via OpenTelemetry is now native on Vercel.
- **SQLite Concurrency**: Concurrent access can be improved using WAL/WAL2, avoiding typical lock errors during parallel ingestion.
- **Agents and Protocols**: MCP remains the primary focus for tool execution standardization. Moving towards structured DAG workflows is recommended to secure deterministic agent outputs.`,
    sources: ["feed-item-1", "feed-item-2", "feed-item-3", "feed-item-6"]
  };
}

export let isMockScanning = false;

export function triggerMockScan() {
  if (isMockScanning) return;
  isMockScanning = true;
  
  setTimeout(() => {
    isMockScanning = false;
    
    // Check if item is already added to prevent duplicates
    if (!MOCK_FEED.find(x => x.id === "feed-item-deepseek")) {
      const newItem = {
        id: "feed-item-deepseek",
        title: "Show HN: DeepSeek-V3 Open-Source Code Repository & Model Weights",
        url: "https://github.com/deepseek-ai/DeepSeek-V3",
        source: "github_trending",
        collected_at: new Date().toISOString(),
        relevance_score: 10,
        relevance_reasons: [
          "braian:ai agent,vertical ai",
          "infra_comune:sqlite,claude code"
        ],
        summary: "DeepSeek has open-sourced their V3 model weights and code repo, asserting state-of-the-art results on key coding benchmarks at a fraction of the training cost of similar models.",
        deep_status: "done",
        deep_reason: "Successfully parsed open-source repository details.",
        deep_transient: false
      };
      
      MOCK_FEED.unshift(newItem);
      
      // Update stats
      MOCK_STATS.items_24h += 1;
      MOCK_STATS.by_source.github_trending += 1;
      MOCK_STATS.last_cycle_at = new Date().toISOString();
    }
  }, 10000); // 10 seconds mock scan duration
}
