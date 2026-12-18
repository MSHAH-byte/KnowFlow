# LangChain RAG — EduAI Thesis Q&A

A document-based Retrieval-Augmented Generation (RAG) system built using LangChain.

This project rebuilds an existing RAG pipeline using LangChain abstractions for document loading, text splitting, embeddings, vector storage, retrieval, reranking, prompt construction, and LLM interaction.

The system uses an academic thesis as its knowledge source and provides an interactive terminal interface for asking questions about the document.

## Architecture

```text
                 PDF Document
                      |
                      v
                 PyPDFLoader
                      |
                      v
        RecursiveCharacterTextSplitter
                      |
                      v
             HuggingFace Embeddings
                      |
                      v
                Chroma Vector Store
                      |
                      v
               LangChain Retriever
                      |
                      v
                Top 10 Candidates
                      |
                      v
              Cross-Encoder Reranking
                      |
                      v
                 Top 5 Documents
                      |
                      v
                ChatPromptTemplate
                      |
                      v
                  Ollama LLM
                      |
                      v
                    Answer
```

## Features

- PDF document loading and text extraction.
- Recursive text splitting with configurable chunk size and overlap.
- Local HuggingFace embedding models.
- Chroma vector database for persistent vector storage during execution.
- Semantic similarity-based retrieval.
- Top-k document retrieval.
- Cross-Encoder reranking for improved relevance.
- Structured prompt construction using LangChain.
- Local LLM inference through Ollama.
- Interactive terminal-based question answering.
- LangChain Expression Language (LCEL) for chain composition.

## Tech Stack

| Technology | Purpose |
|---|---|
| Python 3.12 | Core programming language |
| LangChain | RAG pipeline orchestration |
| LangChain Community | Document loaders and integrations |
| LangChain Chroma | Vector store integration |
| LangChain HuggingFace | Embedding integration |
| LangChain Text Splitters | Document chunking |
| PyPDF | PDF processing |
| Sentence Transformers | Embeddings and reranking |
| ChromaDB | Vector storage |
| Ollama | Local LLM inference |

## Project Structure

```text
RAG_LangChain/
│
├── data/
│   └── thesis.pdf
│
├── src/
│   ├── loader.py
│   ├── chunker.py
│   ├── embeddings.py
│   ├── vectorstore.py
│   ├── reranker.py
│   ├── prompt.py
│   ├── generator.py
│   └── chain.py
│
├── .gitignore
├── main.py
├── requirements.txt
└── README.md
```

The academic thesis PDF is excluded from Git using `.gitignore`.

## Getting Started

### Prerequisites

Before running the project, make sure you have:

- Python 3.12
- Git
- Ollama installed
- A compatible local Ollama chat model

### 1. Clone the Repository

```bash
git clone <repository-url>
cd RAG_LangChain
```

### 2. Create a Virtual Environment

```bash
python -m venv .venv
```

### 3. Activate the Virtual Environment

**Windows PowerShell:**

```powershell
.venv\Scripts\Activate.ps1
```

**Linux / macOS:**

```bash
source .venv/bin/activate
```

### 4. Install Dependencies

```bash
pip install -r requirements.txt
```

### 5. Configure Ollama

Install Ollama from:

https://ollama.com/

Make sure the Ollama service is running and a compatible chat model is available.

The development environment uses a custom local model:

```text
eduai-finetuned:latest
```

This model is not included in the repository.

If you want to use another Ollama model, update the model name in:

```text
src/generator.py
```

### 6. Add Your PDF Document

Place your academic thesis or another supported PDF document inside the `data/` directory.

The application expects the following filename by default:

```text
data/thesis.pdf
```

The PDF is not included in the Git repository.

## Running the Application

Start the interactive terminal application:

```bash
python main.py
```

The application launches an interactive session:

```text
EduAI RAG Assistant

Ask questions about the thesis.
Type 'exit' or 'quit' to quit.

Ask a question:
```

Enter questions related to the document to receive context-based answers.

Type `exit` or `quit` to terminate the session.

## Retrieval Pipeline

The project implements a two-stage retrieval process to improve the relevance of the context supplied to the language model.

### Stage 1: Semantic Retrieval

The Chroma vector store retrieves the top 10 candidate document chunks based on semantic similarity to the user's question.

### Stage 2: Cross-Encoder Reranking

A Cross-Encoder evaluates the relevance of each retrieved chunk against the original query.

The 10 candidates are reranked, and the top 5 most relevant documents are selected.

### Stage 3: Context-Based Generation

The selected documents are passed into a structured prompt, which is then processed by the local Ollama model to generate an answer.

```text
User Question
      |
      v
Semantic Retrieval
      |
      v
  Top 10 Chunks
      |
      v
Cross-Encoder
   Reranking
      |
      v
  Top 5 Chunks
      |
      v
Prompt Construction
      |
      v
  Ollama LLM
      |
      v
 Generated Answer
```

## LangChain Abstractions

The project intentionally uses individual LangChain components to demonstrate how the framework simplifies RAG development while keeping the underlying pipeline understandable.

| Component | LangChain Implementation |
|---|---|
| Document Loading | `PyPDFLoader` |
| Text Splitting | `RecursiveCharacterTextSplitter` |
| Embeddings | `HuggingFaceEmbeddings` |
| Vector Store | `Chroma` |
| Retrieval | LangChain Retriever |
| Prompt Construction | `ChatPromptTemplate` |
| LLM Integration | `ChatOllama` |
| Chain Composition | LangChain Expression Language (LCEL) |

### LCEL Chain Composition

The prompt and language model are composed using LangChain Expression Language:

```python
prompt | llm
```

This provides a clean interface for connecting prompt construction and LLM execution.

### Custom Cross-Encoder Component

The Cross-Encoder reranker remains a custom component.

It is responsible for scoring retrieved document chunks against the user's query and selecting the most relevant context.

This keeps the retrieval strategy visible rather than hiding the entire pipeline behind a single abstraction.

## Learning Objectives

This project was developed to understand LangChain by rebuilding an existing RAG implementation.

The original system was implemented using:

- Python
- Sentence Transformers
- ChromaDB
- Cross-Encoder reranking
- Ollama

The LangChain implementation replaces manually managed pipeline components with framework abstractions where appropriate.

The main learning objectives were:

- Understanding the core components of a RAG architecture.
- Learning LangChain document loading and text splitting.
- Integrating HuggingFace embedding models.
- Working with Chroma through LangChain.
- Implementing semantic retrieval and reranking.
- Building structured prompts.
- Connecting local LLMs through Ollama.
- Understanding LCEL chain composition.

The goal is not to hide the implementation behind a framework, but to understand what LangChain simplifies and how its individual components work together.

## Limitations

- Documents must currently be provided in PDF format.
- The input document must be named `thesis.pdf` and placed inside `data/`.
- The application depends on a locally installed Ollama service.
- The configured Ollama model must be available locally.
- The vector store is initialized when the application starts.
- Retrieval quality depends on the embedding model, retrieved chunks, and reranking process.
- The application does not maintain conversational memory between questions.
- The project currently provides a terminal-based interface rather than a web application.

## Future Improvements

Potential improvements include:

- Support for multiple PDF documents.
- Configurable document chunking and retrieval parameters.
- Persistent vector database storage across application runs.
- Conversational memory.
- Source document references in generated answers.
- A web-based user interface.
- Support for additional LLM providers.

## Author

**Muhammad Shah**

Software Engineering Graduate | AI & LLM Applications

- GitHub: https://github.com/MSHAH-byte
- LinkedIn: https://linkedin.com/in/muhammadshah-se