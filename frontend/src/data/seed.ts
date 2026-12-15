import type { Conversation, Citation, KnowFlowDocument, WorkspaceSettings } from "@/types/knowflow";

const seedReferenceTime = Date.parse("2026-12-15T12:00:00.000Z");
const day = (offset: number) => new Date(seedReferenceTime - offset * 86400000).toISOString();

export const seedDocuments: KnowFlowDocument[] = [
  { id: "doc-climate", name: "Climate Adaptation in Coastal Cities.pdf", size: 4_800_000, uploadedAt: day(0), pages: 48, chunkCount: 126, status: "indexed", summary: "A comparative study of urban resilience strategies across coastal regions.", color: "indigo" },
  { id: "doc-product", name: "Product Discovery Field Guide.pdf", size: 2_100_000, uploadedAt: day(1), pages: 32, chunkCount: 84, status: "indexed", summary: "Research methods for understanding user needs and shaping product bets.", color: "violet" },
  { id: "doc-energy", name: "Renewable Energy Markets 2025.pdf", size: 6_400_000, uploadedAt: day(2), pages: 96, chunkCount: 251, status: "indexed", summary: "Market outlook covering solar, wind, storage, and policy trends.", color: "amber" },
  { id: "doc-design", name: "Design Systems at Scale.pdf", size: 3_200_000, uploadedAt: day(3), pages: 58, chunkCount: 149, status: "indexed", summary: "A practical framework for building and maintaining design systems.", color: "sky" },
  { id: "doc-health", name: "Digital Health Equity Review.pdf", size: 5_700_000, uploadedAt: day(4), pages: 77, chunkCount: 206, status: "indexed", summary: "Evidence on access, adoption, and outcomes in digital health programs.", color: "emerald" },
  { id: "doc-ml", name: "Practical Machine Learning Operations.pdf", size: 8_900_000, uploadedAt: day(5), pages: 144, chunkCount: 382, status: "indexed", summary: "Operational patterns for reliable model delivery and monitoring.", color: "rose" },
  { id: "doc-remote", name: "Remote Work and Team Performance.pdf", size: 1_800_000, uploadedAt: day(6), pages: 29, chunkCount: 76, status: "indexed", summary: "Longitudinal findings on distributed collaboration and team health.", color: "cyan" },
  { id: "doc-supply", name: "Supply Chain Risk Playbook.pdf", size: 3_900_000, uploadedAt: day(7), pages: 64, chunkCount: 171, status: "indexed", summary: "Risk mapping and continuity planning for global supply networks.", color: "orange" },
  { id: "doc-learning", name: "Learning Science for Adults.pdf", size: 2_600_000, uploadedAt: day(8), pages: 41, chunkCount: 109, status: "indexed", summary: "An overview of retrieval practice, feedback, and durable learning.", color: "lime" },
  { id: "doc-trust", name: "Trustworthy AI Governance Framework.pdf", size: 4_300_000, uploadedAt: day(9), pages: 71, chunkCount: 0, status: "embedding", summary: "Governance controls and accountability models for AI systems.", color: "blue" },
  { id: "doc-quarterly", name: "Q3 Customer Insights.pdf", size: 1_500_000, uploadedAt: day(10), pages: 24, chunkCount: 0, status: "extracting", summary: "Customer interviews and feedback themes from the third quarter.", color: "pink" },
  { id: "doc-archive", name: "Legacy Platform Migration Notes.pdf", size: 7_200_000, uploadedAt: day(13), pages: 112, chunkCount: 0, status: "failed", summary: "Migration planning notes for a legacy platform modernization.", color: "slate", error: "Text extraction could not read several pages. Try processing again." },
];

const cite = (id: string, docId: string, page: number, chunkId: string, passage: string, relevance: number): Citation => ({ id, documentId: docId, page, chunkId, passage, relevance });
const citationsA = [
  cite("cite-a1", "doc-climate", 18, "climate-p18-c2", "Cities that combine nature-based infrastructure with targeted upgrades to drainage systems report stronger protection across a wider range of climate scenarios.", 0.91),
  cite("cite-a2", "doc-supply", 27, "supply-p27-c1", "Scenario planning helps teams identify single points of failure before they become operational disruptions.", 0.83),
];

export const seedConversations: Conversation[] = [
  { id: "chat-resilience", title: "Building resilient operations", documentIds: ["doc-climate", "doc-supply"], scopeMode: "selected", createdAt: day(1), updatedAt: day(0), messages: [
    { id: "msg-r1", role: "user", content: "What do these reports suggest about building resilience before a disruption?", createdAt: day(1), citations: [] },
    { id: "msg-r2", role: "assistant", content: "Both reports point to **proactive planning** as the strongest common theme. Coastal cities combine nature-based infrastructure with targeted drainage upgrades, while supply-chain teams map dependencies and rehearse disruption scenarios. Together, they suggest that resilience comes from identifying vulnerabilities early and investing in multiple layers of response.", createdAt: day(1), citations: citationsA, evidence: "sufficient" },
  ] },
  { id: "chat-discovery", title: "Making research more actionable", documentIds: ["doc-product", "doc-learning"], scopeMode: "selected", createdAt: day(3), updatedAt: day(2), messages: [
    { id: "msg-d1", role: "user", content: "How can teams turn user research into lasting product decisions?", createdAt: day(3), citations: [] },
    { id: "msg-d2", role: "assistant", content: "The field guide recommends tying each insight to a concrete decision and sharing it with the people who can act on it. The learning review adds that spaced follow-ups make key findings easier to recall.", createdAt: day(3), citations: [cite("cite-d1", "doc-product", 16, "product-p16-c3", "A research insight earns its place when it changes a decision, a priority, or a testable assumption.", 0.88)], evidence: "partial" },
  ] },
  { id: "chat-energy", title: "Energy storage market signals", documentIds: ["doc-energy"], scopeMode: "single", createdAt: day(7), updatedAt: day(6), messages: [] },
];

export const seedSettings: WorkspaceSettings = { displayName: "Alex Morgan", email: "alex@knowflow.ai", workspaceName: "Northstar Research", provider: "Ollama (local)", topK: 10, defaultScope: "all" };
