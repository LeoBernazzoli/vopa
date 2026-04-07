# Document Chunking Strategies Research Documentation

## Overview

Document chunking is the process of dividing large documents into smaller, semantically meaningful segments suitable for embedding and retrieval. Effective chunking preserves context while maintaining optimal sizes for LLM processing.

## Optimal Chunk Sizes

### Research-Based Guidelines

| Use Case | Token Range | Character Range | Rationale |
|----------|-------------|-----------------|-----------|
| Embedding/RAG | 500-1000 | 2000-4000 | Balance context vs specificity |
| LLM Context | 512-2048 | 2048-8192 | Fits most model windows |
| Fine-grained search | 100-300 | 400-1200 | Higher precision |
| Document summary | 1000-2000 | 4000-8000 | Captures sections |

### PCVM-Specific Configuration

```python
CHUNKING_CONFIG = {
    # Primary chunking parameters
    "target_tokens": 750,        # Optimal for concept extraction
    "min_tokens": 200,           # Avoid tiny fragments
    "max_tokens": 1200,          # Hard limit
    "overlap_tokens": 100,       # Context preservation

    # Character-based fallback
    "target_chars": 3000,
    "min_chars": 800,
    "max_chars": 4800,
    "overlap_chars": 400,

    # Semantic parameters
    "preserve_sentences": True,
    "preserve_paragraphs": True,
    "preserve_sections": True,
}
```

## Chunking Strategies

### 1. Fixed-Size Chunking

Simple but often breaks semantic units.

```python
from typing import List

def fixed_size_chunk(
    text: str,
    chunk_size: int = 1000,
    overlap: int = 100
) -> List[str]:
    """
    Basic fixed-size chunking with overlap.
    Not recommended for semantic content.
    """
    chunks = []
    start = 0

    while start < len(text):
        end = start + chunk_size
        chunk = text[start:end]
        chunks.append(chunk)
        start = end - overlap

    return chunks
```

### 2. Sentence-Aware Chunking

Preserves sentence boundaries.

```python
import re
from typing import List, Tuple

def sentence_chunk(
    text: str,
    target_size: int = 1000,
    max_size: int = 1500
) -> List[str]:
    """
    Chunk at sentence boundaries to preserve meaning.
    """
    # Split into sentences
    sentences = re.split(r'(?<=[.!?])\s+', text)

    chunks = []
    current_chunk = []
    current_size = 0

    for sentence in sentences:
        sentence_size = len(sentence)

        if current_size + sentence_size > max_size and current_chunk:
            # Save current chunk
            chunks.append(' '.join(current_chunk))
            current_chunk = []
            current_size = 0

        current_chunk.append(sentence)
        current_size += sentence_size

    # Add remaining
    if current_chunk:
        chunks.append(' '.join(current_chunk))

    return chunks
```

### 3. Paragraph-Aware Chunking

Groups related paragraphs together.

```python
def paragraph_chunk(
    text: str,
    target_size: int = 1000,
    max_size: int = 1500
) -> List[str]:
    """
    Chunk at paragraph boundaries.
    Merges small paragraphs, splits large ones.
    """
    # Split by double newlines (paragraphs)
    paragraphs = re.split(r'\n\s*\n', text)

    chunks = []
    current_chunk = []
    current_size = 0

    for para in paragraphs:
        para = para.strip()
        if not para:
            continue

        para_size = len(para)

        # If paragraph alone exceeds max, split it
        if para_size > max_size:
            if current_chunk:
                chunks.append('\n\n'.join(current_chunk))
                current_chunk = []
                current_size = 0

            # Split large paragraph at sentences
            sub_chunks = sentence_chunk(para, target_size, max_size)
            chunks.extend(sub_chunks)
            continue

        # Check if adding would exceed target
        if current_size + para_size > target_size and current_chunk:
            chunks.append('\n\n'.join(current_chunk))
            current_chunk = []
            current_size = 0

        current_chunk.append(para)
        current_size += para_size

    if current_chunk:
        chunks.append('\n\n'.join(current_chunk))

    return chunks
```

### 4. Structure-Aware Chunking

Respects document structure (headers, sections).

```python
import re
from dataclasses import dataclass
from typing import List, Optional

@dataclass
class DocumentSection:
    """Represents a document section with hierarchy."""
    level: int
    title: str
    content: str
    parent: Optional['DocumentSection'] = None
    children: List['DocumentSection'] = None

    def __post_init__(self):
        if self.children is None:
            self.children = []


class StructureAwareChunker:
    """Chunk documents while preserving hierarchical structure."""

    def __init__(
        self,
        target_size: int = 1000,
        max_size: int = 1500,
        preserve_hierarchy: bool = True
    ):
        self.target_size = target_size
        self.max_size = max_size
        self.preserve_hierarchy = preserve_hierarchy

    def chunk(self, text: str) -> List[dict]:
        """
        Chunk document preserving structure.

        Returns list of:
        {
            "content": str,
            "metadata": {
                "section_path": ["Chapter 1", "Section 1.1"],
                "level": int
            }
        }
        """
        # Parse document structure
        sections = self._parse_sections(text)

        # Generate chunks from sections
        chunks = []
        for section in sections:
            section_chunks = self._chunk_section(section)
            chunks.extend(section_chunks)

        return chunks

    def _parse_sections(self, text: str) -> List[DocumentSection]:
        """Parse markdown-style headers into sections."""
        # Match headers: # Header, ## Subheader, etc.
        header_pattern = r'^(#{1,6})\s+(.+)$'

        lines = text.split('\n')
        root_sections = []
        section_stack = []

        current_content = []

        for line in lines:
            header_match = re.match(header_pattern, line)

            if header_match:
                # Save previous content
                if section_stack and current_content:
                    section_stack[-1].content = '\n'.join(current_content)
                    current_content = []

                level = len(header_match.group(1))
                title = header_match.group(2)

                new_section = DocumentSection(level=level, title=title, content="")

                # Find parent
                while section_stack and section_stack[-1].level >= level:
                    section_stack.pop()

                if section_stack:
                    section_stack[-1].children.append(new_section)
                    new_section.parent = section_stack[-1]
                else:
                    root_sections.append(new_section)

                section_stack.append(new_section)
            else:
                current_content.append(line)

        # Save final content
        if section_stack and current_content:
            section_stack[-1].content = '\n'.join(current_content)

        return root_sections

    def _chunk_section(self, section: DocumentSection) -> List[dict]:
        """Chunk a single section, preserving hierarchy info."""
        chunks = []

        # Build section path
        path = [section.title]
        parent = section.parent
        while parent:
            path.insert(0, parent.title)
            parent = parent.parent

        # Chunk the content
        content = section.content.strip()

        if len(content) <= self.max_size:
            if content:
                chunks.append({
                    "content": f"# {section.title}\n\n{content}" if self.preserve_hierarchy else content,
                    "metadata": {
                        "section_path": path,
                        "level": section.level,
                        "section_title": section.title
                    }
                })
        else:
            # Split large sections
            sub_chunks = paragraph_chunk(content, self.target_size, self.max_size)
            for i, sub_chunk in enumerate(sub_chunks):
                chunks.append({
                    "content": f"# {section.title} (Part {i+1})\n\n{sub_chunk}" if self.preserve_hierarchy else sub_chunk,
                    "metadata": {
                        "section_path": path,
                        "level": section.level,
                        "section_title": section.title,
                        "part": i + 1,
                        "total_parts": len(sub_chunks)
                    }
                })

        # Recursively chunk children
        for child in section.children:
            chunks.extend(self._chunk_section(child))

        return chunks
```

### 5. Semantic Chunking

Uses embeddings to find natural break points.

```python
import numpy as np
from typing import List, Tuple

class SemanticChunker:
    """
    Chunk based on semantic similarity between sentences.
    Breaks at points where topic changes.
    """

    def __init__(
        self,
        embedding_model,
        similarity_threshold: float = 0.5,
        target_size: int = 1000
    ):
        self.model = embedding_model
        self.threshold = similarity_threshold
        self.target_size = target_size

    def chunk(self, text: str) -> List[str]:
        """Chunk text at semantic boundaries."""
        # Split into sentences
        sentences = re.split(r'(?<=[.!?])\s+', text)

        if len(sentences) < 2:
            return [text]

        # Embed all sentences
        embeddings = self.model.encode(sentences)

        # Calculate similarity between adjacent sentences
        similarities = []
        for i in range(len(embeddings) - 1):
            sim = self._cosine_similarity(embeddings[i], embeddings[i+1])
            similarities.append(sim)

        # Find break points (low similarity = topic change)
        break_points = self._find_break_points(sentences, similarities)

        # Create chunks
        chunks = []
        start = 0

        for bp in break_points:
            chunk = ' '.join(sentences[start:bp+1])
            if chunk.strip():
                chunks.append(chunk)
            start = bp + 1

        # Add remaining
        if start < len(sentences):
            chunk = ' '.join(sentences[start:])
            if chunk.strip():
                chunks.append(chunk)

        return chunks

    def _cosine_similarity(self, a: np.ndarray, b: np.ndarray) -> float:
        return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))

    def _find_break_points(
        self,
        sentences: List[str],
        similarities: List[float]
    ) -> List[int]:
        """Find optimal break points based on similarity drops."""
        break_points = []
        current_size = 0

        for i, (sent, sim) in enumerate(zip(sentences[:-1], similarities)):
            current_size += len(sent)

            # Break if similarity drops below threshold AND size is adequate
            if sim < self.threshold and current_size >= self.target_size * 0.5:
                break_points.append(i)
                current_size = 0

            # Force break if too large
            elif current_size >= self.target_size * 1.5:
                break_points.append(i)
                current_size = 0

        return break_points
```

## PDF Parsing

### PyMuPDF (fitz) - Recommended

Fast and accurate PDF text extraction.

```python
import fitz  # PyMuPDF
from typing import List, Dict, Any
from dataclasses import dataclass

@dataclass
class PDFPage:
    """Extracted PDF page content."""
    number: int
    text: str
    blocks: List[Dict[str, Any]]
    images: List[bytes]


class PyMuPDFParser:
    """Extract text and structure from PDFs using PyMuPDF."""

    def __init__(self, preserve_layout: bool = True):
        self.preserve_layout = preserve_layout

    def parse(self, pdf_path: str) -> List[PDFPage]:
        """Parse PDF and extract content by page."""
        pages = []

        with fitz.open(pdf_path) as doc:
            for page_num, page in enumerate(doc):
                # Extract text
                if self.preserve_layout:
                    text = page.get_text("text")
                else:
                    text = page.get_text("text", sort=True)

                # Extract blocks (paragraphs, headers, etc.)
                blocks = page.get_text("dict")["blocks"]

                # Extract images
                images = []
                for img in page.get_images():
                    xref = img[0]
                    base_image = doc.extract_image(xref)
                    images.append(base_image["image"])

                pages.append(PDFPage(
                    number=page_num + 1,
                    text=text,
                    blocks=blocks,
                    images=images
                ))

        return pages

    def extract_text(self, pdf_path: str) -> str:
        """Extract all text from PDF."""
        pages = self.parse(pdf_path)
        return '\n\n'.join(p.text for p in pages)

    def extract_with_metadata(self, pdf_path: str) -> List[Dict]:
        """Extract text with page metadata."""
        pages = self.parse(pdf_path)

        return [
            {
                "content": page.text,
                "metadata": {
                    "page_number": page.number,
                    "has_images": len(page.images) > 0,
                    "block_count": len(page.blocks)
                }
            }
            for page in pages
        ]
```

### pdfplumber - Table-Focused

Better for documents with tables.

```python
import pdfplumber
from typing import List, Dict, Optional

class PDFPlumberParser:
    """Extract text and tables from PDFs."""

    def parse_with_tables(self, pdf_path: str) -> List[Dict]:
        """Parse PDF extracting both text and tables."""
        results = []

        with pdfplumber.open(pdf_path) as pdf:
            for page_num, page in enumerate(pdf.pages):
                # Extract text
                text = page.extract_text() or ""

                # Extract tables
                tables = []
                for table in page.extract_tables():
                    if table:
                        tables.append(self._table_to_markdown(table))

                results.append({
                    "page": page_num + 1,
                    "text": text,
                    "tables": tables,
                    "width": page.width,
                    "height": page.height
                })

        return results

    def _table_to_markdown(self, table: List[List]) -> str:
        """Convert table to Markdown format."""
        if not table or not table[0]:
            return ""

        lines = []

        # Header
        header = table[0]
        lines.append("| " + " | ".join(str(c or "") for c in header) + " |")
        lines.append("| " + " | ".join("---" for _ in header) + " |")

        # Rows
        for row in table[1:]:
            lines.append("| " + " | ".join(str(c or "") for c in row) + " |")

        return '\n'.join(lines)
```

### Unstructured.io Integration

Comprehensive document parsing library.

```python
from unstructured.partition.auto import partition
from unstructured.chunking.title import chunk_by_title

class UnstructuredParser:
    """Parse documents using unstructured.io library."""

    def parse(self, file_path: str) -> List[Dict]:
        """
        Auto-detect and parse document type.
        Supports: PDF, DOCX, PPTX, HTML, TXT, MD, etc.
        """
        elements = partition(filename=file_path)

        return [
            {
                "content": str(element),
                "type": type(element).__name__,
                "metadata": element.metadata.to_dict() if hasattr(element, 'metadata') else {}
            }
            for element in elements
        ]

    def chunk_by_sections(
        self,
        file_path: str,
        max_characters: int = 1500,
        combine_under_n_chars: int = 500
    ) -> List[Dict]:
        """
        Parse and chunk by document sections/titles.
        """
        elements = partition(filename=file_path)

        chunks = chunk_by_title(
            elements,
            max_characters=max_characters,
            combine_text_under_n_chars=combine_under_n_chars
        )

        return [
            {
                "content": str(chunk),
                "metadata": {
                    "type": type(chunk).__name__,
                }
            }
            for chunk in chunks
        ]
```

## PCVM Document Processing Pipeline

### Complete Chunking Pipeline

```python
from pathlib import Path
from typing import List, Dict, Union
import hashlib

class PCVMDocumentProcessor:
    """
    Complete document processing pipeline for PCVM.
    Handles various document types and produces consistent chunks.
    """

    def __init__(
        self,
        chunker_config: dict = None,
        embedding_model = None
    ):
        self.config = chunker_config or CHUNKING_CONFIG
        self.embedding_model = embedding_model

        # Initialize parsers
        self.pdf_parser = PyMuPDFParser()
        self.structure_chunker = StructureAwareChunker(
            target_size=self.config["target_chars"],
            max_size=self.config["max_chars"]
        )

        if embedding_model:
            self.semantic_chunker = SemanticChunker(
                embedding_model,
                target_size=self.config["target_chars"]
            )

    def process(self, file_path: Union[str, Path]) -> List[Dict]:
        """
        Process a document file into chunks.

        Returns:
            List of {
                "content": str,
                "metadata": {
                    "source": str,
                    "chunk_id": str,
                    "page": int (if PDF),
                    "section_path": List[str] (if structured),
                    ...
                }
            }
        """
        file_path = Path(file_path)
        suffix = file_path.suffix.lower()

        # Extract raw text based on file type
        if suffix == '.pdf':
            raw_content = self._process_pdf(file_path)
        elif suffix in ['.md', '.markdown']:
            raw_content = self._process_markdown(file_path)
        elif suffix == '.txt':
            raw_content = self._process_text(file_path)
        elif suffix in ['.docx', '.doc']:
            raw_content = self._process_docx(file_path)
        else:
            raise ValueError(f"Unsupported file type: {suffix}")

        # Generate chunk IDs
        for chunk in raw_content:
            chunk["metadata"]["chunk_id"] = self._generate_chunk_id(
                file_path.name, chunk["content"]
            )

        return raw_content

    def _process_pdf(self, file_path: Path) -> List[Dict]:
        """Process PDF file."""
        pages = self.pdf_parser.parse(str(file_path))

        all_chunks = []
        for page in pages:
            # Use structure-aware chunking
            page_chunks = self.structure_chunker.chunk(page.text)

            for chunk in page_chunks:
                chunk["metadata"]["source"] = str(file_path)
                chunk["metadata"]["page"] = page.number
                all_chunks.append(chunk)

        return all_chunks

    def _process_markdown(self, file_path: Path) -> List[Dict]:
        """Process Markdown file."""
        with open(file_path, 'r', encoding='utf-8') as f:
            text = f.read()

        chunks = self.structure_chunker.chunk(text)

        for chunk in chunks:
            chunk["metadata"]["source"] = str(file_path)

        return chunks

    def _process_text(self, file_path: Path) -> List[Dict]:
        """Process plain text file."""
        with open(file_path, 'r', encoding='utf-8') as f:
            text = f.read()

        # Use paragraph chunking for plain text
        raw_chunks = paragraph_chunk(
            text,
            self.config["target_chars"],
            self.config["max_chars"]
        )

        return [
            {
                "content": chunk,
                "metadata": {"source": str(file_path)}
            }
            for chunk in raw_chunks
        ]

    def _process_docx(self, file_path: Path) -> List[Dict]:
        """Process Word document."""
        try:
            from docx import Document
        except ImportError:
            raise ImportError("python-docx required: pip install python-docx")

        doc = Document(str(file_path))
        text = '\n\n'.join([p.text for p in doc.paragraphs if p.text.strip()])

        chunks = self.structure_chunker.chunk(text)

        for chunk in chunks:
            chunk["metadata"]["source"] = str(file_path)

        return chunks

    def _generate_chunk_id(self, filename: str, content: str) -> str:
        """Generate unique ID for chunk."""
        hash_input = f"{filename}:{content[:100]}"
        return hashlib.md5(hash_input.encode()).hexdigest()[:12]


    def process_batch(self, file_paths: List[Union[str, Path]]) -> List[Dict]:
        """Process multiple documents."""
        all_chunks = []

        for path in file_paths:
            try:
                chunks = self.process(path)
                all_chunks.extend(chunks)
            except Exception as e:
                print(f"Error processing {path}: {e}")
                continue

        return all_chunks
```

## Chunk Overlap Strategies

### Sliding Window with Overlap

```python
def sliding_window_chunk(
    text: str,
    window_size: int = 1000,
    stride: int = 800
) -> List[Dict]:
    """
    Create overlapping chunks using sliding window.
    Overlap = window_size - stride
    """
    chunks = []
    start = 0

    while start < len(text):
        end = start + window_size
        chunk_text = text[start:end]

        chunks.append({
            "content": chunk_text,
            "metadata": {
                "start_char": start,
                "end_char": min(end, len(text)),
                "overlap_prev": start > 0,
                "overlap_next": end < len(text)
            }
        })

        start += stride

    return chunks
```

### Context-Preserving Overlap

```python
def context_preserving_chunk(
    text: str,
    target_size: int = 1000,
    context_sentences: int = 2
) -> List[Dict]:
    """
    Add context from previous chunk to maintain continuity.
    """
    sentences = re.split(r'(?<=[.!?])\s+', text)

    chunks = []
    current_chunk = []
    current_size = 0
    previous_context = []

    for i, sentence in enumerate(sentences):
        current_chunk.append(sentence)
        current_size += len(sentence)

        if current_size >= target_size:
            # Build chunk with context
            context_text = ' '.join(previous_context) if previous_context else ""
            main_text = ' '.join(current_chunk)

            chunks.append({
                "content": f"{context_text} {main_text}".strip() if context_text else main_text,
                "metadata": {
                    "has_context": bool(context_text),
                    "context_sentences": len(previous_context)
                }
            })

            # Save context for next chunk
            previous_context = current_chunk[-context_sentences:]
            current_chunk = []
            current_size = 0

    # Handle remaining
    if current_chunk:
        context_text = ' '.join(previous_context) if previous_context else ""
        main_text = ' '.join(current_chunk)
        chunks.append({
            "content": f"{context_text} {main_text}".strip() if context_text else main_text,
            "metadata": {
                "has_context": bool(context_text),
                "context_sentences": len(previous_context)
            }
        })

    return chunks
```

## Quality Metrics

### Chunk Quality Assessment

```python
from typing import Dict, List
import numpy as np

class ChunkQualityAnalyzer:
    """Analyze quality of chunking results."""

    def analyze(self, chunks: List[Dict]) -> Dict:
        """Compute quality metrics for chunks."""
        contents = [c["content"] for c in chunks]
        sizes = [len(c) for c in contents]

        return {
            "count": len(chunks),
            "avg_size": np.mean(sizes),
            "std_size": np.std(sizes),
            "min_size": np.min(sizes),
            "max_size": np.max(sizes),
            "size_variance_ratio": np.std(sizes) / np.mean(sizes),
            "tiny_chunks": sum(1 for s in sizes if s < 200),
            "large_chunks": sum(1 for s in sizes if s > 2000),
            "sentence_completeness": self._check_sentence_completeness(contents),
        }

    def _check_sentence_completeness(self, contents: List[str]) -> float:
        """Check if chunks end with complete sentences."""
        complete = 0
        for content in contents:
            content = content.strip()
            if content and content[-1] in '.!?':
                complete += 1
        return complete / len(contents) if contents else 0

    def suggest_improvements(self, metrics: Dict) -> List[str]:
        """Suggest chunking improvements based on metrics."""
        suggestions = []

        if metrics["size_variance_ratio"] > 0.5:
            suggestions.append("High size variance - consider more consistent chunking strategy")

        if metrics["tiny_chunks"] > metrics["count"] * 0.1:
            suggestions.append(f"{metrics['tiny_chunks']} tiny chunks (<200 chars) - consider merging")

        if metrics["large_chunks"] > metrics["count"] * 0.1:
            suggestions.append(f"{metrics['large_chunks']} large chunks (>2000 chars) - consider splitting")

        if metrics["sentence_completeness"] < 0.9:
            suggestions.append("Some chunks don't end with complete sentences - use sentence-aware chunking")

        return suggestions
```

## Best Practices

### 1. Choose Strategy Based on Document Type

```python
STRATEGY_RECOMMENDATIONS = {
    "technical_documentation": {
        "strategy": "structure_aware",
        "preserve_headers": True,
        "target_size": 800,
    },
    "academic_paper": {
        "strategy": "semantic",
        "preserve_citations": True,
        "target_size": 1000,
    },
    "training_manual": {
        "strategy": "structure_aware",
        "preserve_numbered_lists": True,
        "target_size": 600,
    },
    "legal_document": {
        "strategy": "paragraph",
        "preserve_sections": True,
        "target_size": 1200,
    },
    "general": {
        "strategy": "paragraph",
        "target_size": 750,
    }
}
```

### 2. Metadata Preservation

```python
ESSENTIAL_METADATA = [
    "source",           # Original file path
    "chunk_id",         # Unique identifier
    "page_number",      # For PDFs
    "section_path",     # Hierarchical location
    "has_tables",       # Contains tabular data
    "has_code",         # Contains code blocks
    "language",         # Detected language
]
```

### 3. Pre-processing Steps

```python
def preprocess_text(text: str) -> str:
    """Clean text before chunking."""
    # Remove excessive whitespace
    text = re.sub(r'\s+', ' ', text)

    # Normalize line breaks
    text = re.sub(r'\n{3,}', '\n\n', text)

    # Remove page numbers/headers (if extracted from PDF)
    text = re.sub(r'^\d+\s*$', '', text, flags=re.MULTILINE)

    # Fix broken hyphenation
    text = re.sub(r'(\w)-\n(\w)', r'\1\2', text)

    return text.strip()
```

### 4. Post-processing Validation

```python
def validate_chunks(chunks: List[Dict]) -> List[Dict]:
    """Validate and filter chunks."""
    valid_chunks = []

    for chunk in chunks:
        content = chunk["content"].strip()

        # Skip empty or too small
        if len(content) < 50:
            continue

        # Skip chunks that are just whitespace/punctuation
        if not re.search(r'[a-zA-Z]{3,}', content):
            continue

        chunk["content"] = content
        valid_chunks.append(chunk)

    return valid_chunks
```

## References

1. Langchain Documentation - Text Splitters
2. LlamaIndex - Node Parsers
3. Unstructured.io Documentation
4. PyMuPDF Documentation
5. "Chunking Strategies for LLM Applications" - various blog posts and research
6. Anthropic Claude Documentation - Context Window Best Practices
