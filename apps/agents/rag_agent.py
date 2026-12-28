# Workflow: docs/06-chat-workflow.md → "RAG Agent Pipeline"
import json
from langgraph.graph import StateGraph, START, END
from langchain_core.messages import HumanMessage

from .state import RAGAgentState
from .prompts import RAG_ANSWER_PROMPT
from .vector_store import search


class RAGAgent:
    """LangGraph RAG agent: retrieve documents → generate answer with citations."""

    def __init__(self, llm, topic):
        self.llm = llm
        self.topic = topic
        self.graph = self._build_graph()

    def _build_graph(self):
        graph = StateGraph(RAGAgentState)
        graph.add_node("retriever", self._retriever)
        graph.add_node("generator", self._generator)
        graph.add_edge(START, "retriever")
        graph.add_edge("retriever", "generator")
        graph.add_edge("generator", END)
        return graph.compile()

    def _retriever(self, state: RAGAgentState) -> dict:
        docs = search(self.topic, state.user_query, top_k=5)

        if not docs:
            return {
                "error": "No documents found in the knowledge base for this topic.",
                "insights": "I couldn't find any relevant documents to answer your question. Please ensure documents have been uploaded and indexed for this topic.",
            }

        context_parts = []
        citations = []
        for i, doc in enumerate(docs, 1):
            context_parts.append(
                f"[Document {i}: {doc['filename']}]\n{doc['text']}"
            )
            citations.append({
                "source": f"Document {i}",
                "filename": doc["filename"],
                "content": doc["text"][:200],
                "relevance": "primary" if doc["score"] >= 0.7 else "supporting",
                "score": round(doc["score"], 3),
            })

        formatted_context = "\n\n---\n\n".join(context_parts)
        return {
            "retrieved_docs": formatted_context,
            "citations": citations,
        }

    def _generator(self, state: RAGAgentState) -> dict:
        if state.error:
            return {}

        biz = self.topic.business_context or ''
        business_context = f"\nBUSINESS CONTEXT:\n{biz}\n" if biz else ""
        prompt = RAG_ANSWER_PROMPT.format(
            context=state.retrieved_docs,
            question=state.user_query,
            business_context=business_context,
        )
        response = self.llm.invoke([HumanMessage(content=prompt)])
        return {"insights": response.content.strip()}

    def invoke(self, question: str) -> dict:
        state = RAGAgentState(
            user_query=question,
            collection_name=f"topic_{self.topic.id}",
        )
        result = self.graph.invoke(state)
        return result
