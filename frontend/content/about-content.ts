export type PortfolioProject = {
  id: string;
  name: string;
  eyebrow: string;
  problem: string;
  built: string;
  technicalDetails: string[];
  stack: string[];
  outcome: string;
  workflow: { label: string; detail: string }[];
};

export const aboutContent = {
  name: "Your Name",
  roleLine: "A research workflow built around the paper",
  headline: "From paper search to cited answers.",
  projectIntroduction: [
    "PaperStack brings arXiv discovery and paper-grounded chat into one workflow. Readers can search for papers, choose what to work with, and ask questions about the selected material.",
    "The app processes PDFs into searchable chunks, then uses retrieval to build context for each answer. Responses include paper and page references so readers can go back to the source.",
    "Behind the interface, Next.js connects to a FastAPI backend, Redis/ARQ jobs, Supabase storage, local embeddings, and hosted language models for routing and answer generation.",
  ],
  aboutMeHeading: "About Me",
  aboutMeIntroduction:
    "My focus is software engineering and AI/ML, especially the work that connects language models to useful applications: data, retrieval, APIs, interfaces, and feedback.",
  backgroundPrompt:
    "A 4th year Computer Science Engineer with an ever growing interest in getting my hands dirty in AI applications and designing for users. Based in Mumbai, India.",
  projectsHeading: "PaperStack Architecture",
  projectsDescription: "How the research workflow is assembled, from discovery through evaluation.",
  projects: [
    {
      id: "paperstack",
      name: "PaperStack",
      eyebrow: "Research paper assistant · in development",
      problem:
        "Research discovery and close reading often happen in separate tools. PaperStack brings search, paper-grounded chat, citations, and session metrics into one workflow.",
      built:
        "A web app where users search arXiv, select papers, ingest PDFs, and ask questions with page-level source references.",
      technicalDetails: [
        "PDF text is extracted with pypdf and chunked by words (default 256 words, 50-word overlap).",
        "BAAI/bge-small-en-v1.5 embeddings are generated locally and stored as JSON in Supabase Postgres.",
        "The active retriever combines weighted cosine similarity and lexical token overlap; BM25, RRF, and cross-encoder reranking are not implemented in the active path.",
        "Ingestion, chat, and evaluation run as Redis/ARQ jobs; the chat model is Gemini 2.5 Flash-Lite, with Groq used for intent routing and evaluation judges.",
      ],
      stack: ["Next.js", "React", "TypeScript", "FastAPI", "Python", "Supabase", "Postgres", "Redis", "ARQ", "Sentence Transformers", "Groq", "Gemini"],
      outcome:
        "No controlled application performance benchmark is verified. Historical benchmark reports in the repository are simulation-based, so no speed or quality claims are listed here.",
      workflow: [
        { label: "Discover", detail: "arXiv search" },
        { label: "Prepare", detail: "PDF · chunks · embeddings" },
        { label: "Ask", detail: "retrieval · answer · sources" },
        { label: "Review", detail: "metrics · evaluations" },
      ],
    },
  ] satisfies PortfolioProject[],
  additionalProjects: [] as PortfolioProject[],
  contactHeading: "Have a thoughtful problem to work on?",
  contactDescription:
    "I’m open to conversations about software engineering, AI systems, and research-oriented applications. Add the contact details you want to share below.",
  footerNote: "Made with care; still a work in progress.",
};

