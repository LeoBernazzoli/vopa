# Build-Time Educational Course Generation: Research Report

## Executive Summary

This report synthesizes best practices for generating educational courses from uploaded documents (SOPs, training materials, policies) at build time. The research covers document parsing, learning objective extraction, pedagogical chunking, explanation generation, question generation, source fidelity, and multi-document curriculum synthesis.

---

## 1. Document Parsing & Extraction

### Recommended Tools for Python Pipeline

**Primary Recommendation: Docling (IBM)**

Docling provides the most comprehensive solution for our use case:
- Parses PDF, DOCX, PPTX, XLSX, HTML, and images
- Advanced PDF understanding including page layout, reading order, table structure
- Preserves document hierarchy (titles, headings, paragraphs, lists, tables)
- Exports to Markdown, HTML, JSON
- Local execution for sensitive data

### Alternative Options

| Tool | Best For | Limitations |
|------|----------|-------------|
| Unstructured | High-res table extraction, multi-format | Heavier resource usage |
| Dedoc | Uniform format output | Less advanced table detection |
| PyMuPDF + Camelot | Speed-critical pipelines | More manual integration |

---

## 2. Learning Objective Extraction

### Research Foundation

According to research on structured information extraction using LLMs, fine-tuned large language models can effectively extract structured knowledge from text. The key is using well-defined schemas and providing examples.

### Extraction Strategy

For procedural/policy documents, learning objectives typically map to:
- **Explicit objectives**: "By the end of this section, you will be able to..."
- **Implicit objectives**: Action verbs in procedures (perform, verify, ensure, complete)
- **Compliance requirements**: "Must," "shall," "required to"
- **Assessment criteria**: What determines successful completion

---

## 3. Pedagogical Chunking

### Research Foundation

According to cognitive load research, working memory can hold about 4 chunks of new information at a time. Miller's research established that 3-4 items per chunk is optimal.

Segmentation in multimedia learning shows that breaking lessons into manageable chunks facilitates cognitive processing and schema development.

### Chunking Strategy: Semantic + Pedagogical Hybrid

**Do NOT use simple token-based splitting.** Instead:

1. **Semantic Boundaries**: Use sentence embeddings to detect topic shifts
2. **Structural Boundaries**: Respect document hierarchy (headings, sections)
3. **Pedagogical Boundaries**: Group by learning objective alignment
4. **Cognitive Load Limits**: Target 3-5 key concepts per chunk

---

## 4. Explanation Generation from Procedures

### Research Foundation

Research on procedural knowledge in LLM reasoning shows that LLMs learn to apply procedures from training data containing step-by-step explanations and demonstrations. The key insight: exposing "why" reasoning patterns during generation produces better educational content.

### Transformation Strategy

Transform "how to do X" into "understanding why X works this way":

1. **Contextualize**: Why does this procedure exist?
2. **Rationalize**: Why each step in this order?
3. **Connect**: How does this relate to broader goals?
4. **Anticipate**: What could go wrong without this step?

---

## 5. Question Generation Quality

### Research Foundation

Research demonstrates that LLMs can generate high-quality questions across Bloom's taxonomy levels when provided adequate context and CoT prompting. Key findings:
- Questions at higher cognitive levels (analyze, evaluate, create) require more sophisticated prompting
- Chain-of-thought prompting improves question quality
- Teacher personas improve educational alignment
- Teachers prefer AI-generated questions

---

## 6. Source Fidelity & Grounding

### Research Foundation

According to hallucination mitigation research, combining multiple strategies yields best results. A Stanford study found that combining RAG, RLHF, and guardrails led to 96% reduction in hallucinations.

Research on citation hallucination detection shows that requiring specific line/section citations significantly improves accuracy.

### Grounding Strategy: Citation-First Generation

- Every factual claim must include source reference
- If information isn't in sources, explicitly state it
- Never infer or extrapolate beyond what sources explicitly state
- Quote directly when precision is important

---

## 7. Multi-Document Course Generation

### Research Foundation

Research on prerequisite relation learning shows that identifying dependencies between learning resources is fundamental for curriculum design. Knowledge graph approaches can identify concept prerequisites using semantic web technologies.

### Key Components

1. **Concept Extraction**: Identify key concepts from all documents
2. **Dependency Graph**: Build prerequisite relationships
3. **Module Identification**: Group related concepts
4. **Learning Path**: Topological sort respecting prerequisites
5. **Conflict Detection**: Identify contradicting information across documents

---

## 8. Misconception Prediction

### Research Foundation

Research on AI-supported misconception diagnosis shows that LLMs can predict likely misunderstandings and refine scaffolding. 80% of surveyed teachers recognize AI-predicted misconceptions in their classrooms.

### Categories to Predict

1. **TERMINOLOGY CONFUSION**: Similar-sounding terms, jargon overload
2. **OVERSIMPLIFICATION**: Incomplete mental models
3. **PRIOR KNOWLEDGE INTERFERENCE**: Conflicting existing beliefs
4. **PROCEDURAL ERRORS**: Common mistakes in applying procedures
5. **CAUSAL MISATTRIBUTION**: Wrong understanding of why things work

---

## Key Recommendations Summary

### Document Parsing
- Use Docling as primary parser for multi-format support with structure preservation
- Enable table extraction
- Preserve source positions for citation tracking

### Chunking
- Implement semantic + pedagogical hybrid chunking
- Target 3-5 concepts per chunk (cognitive load research)
- Respect document hierarchy as primary boundaries
- Use sentence embeddings to detect topic shifts

### Learning Objectives
- Use structured extraction with Pydantic schemas
- Align to Bloom's taxonomy from extraction
- Track source citations for each objective

### Explanation Generation
- Transform "how" into "why" using procedural knowledge patterns
- Require inline citations for all claims
- Include context, rationale, connections, and pitfalls

### Question Generation
- Target multiple Bloom's levels per chunk
- Use CoT prompting and teacher personas
- Verify answers against source material
- Generate plausible distractors based on predicted misconceptions

### Source Fidelity
- Implement citation-first generation
- Use RAG with pgvector for large document sets
- Verify citations against source material
- Target 90%+ grounding score

### Multi-Document Synthesis
- Build concept dependency graphs
- Use topological sort for learning path
- Detect and resolve cross-document conflicts
- Align concepts using embedding clustering

---

## Sources

### Document Parsing
- Unstructured: How to Process PDFs in Python
- Technical Comparison: Python Libraries for Document Parsing
- Docling GitHub Repository
- Dedoc GitHub Repository

### Learning Objective Extraction
- Structured Information Extraction from Scientific Text with LLMs (Nature)
- LLMs for Generative Information Extraction Survey (Springer)

### Pedagogical Chunking
- Effects of Segmentation on Cognitive Load (PMC)
- Chunking as a Pedagogy
- Pinecone Chunking Strategies
- Semantic Chunking for RAG

### Question Generation
- Automated Educational Question Generation at Different Bloom's Levels (arXiv)
- How Teachers Can Use LLMs and Bloom's Taxonomy (arXiv)

### Hallucination Prevention & Grounding
- Hallucination Mitigation for RAG-LLMs: A Review (MDPI)
- FACTUM: Citation Hallucination Detection (arXiv)
- Mitigating Hallucination in LLMs Survey (arXiv)

### Multi-Document Curriculum
- Prerequisite Relation Learning: A Survey (ACM)
- Exploring Knowledge Graphs for Concept Prerequisites (Springer)

### Misconception Prediction
- AI-Supported Reflective Planning in Education (arXiv)
- Benchmark for Math Misconceptions (arXiv)
