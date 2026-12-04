import { useNavigate } from "react-router-dom";
import { useEffect, useState } from "react";
import { apiRequest } from "../api";

export default function Dashboard() {
  const navigate = useNavigate();

  const filename = localStorage.getItem("filename");
  const extractedText = localStorage.getItem("extracted_text");
  const documentId = localStorage.getItem("document_id");
  const documentInfo = readJson(localStorage.getItem("document_info"));

  const [summary, setSummary] = useState(localStorage.getItem("summary") || "");
  const [summaryError, setSummaryError] = useState(localStorage.getItem("summary_error") || "");
  const [summaryLoading, setSummaryLoading] = useState(
    Boolean(documentId && !summary && !summaryError)
  );

  // Summarising the whole PDF takes several model calls, so it runs after the
  // upload, while the rest of the dashboard is already usable.
  useEffect(() => {
    if (!summaryLoading) return;
    let cancelled = false;
    apiRequest(`/documents/${documentId}/summary`, { method: "POST" })
      .then((data) => {
        if (cancelled) return;
        setSummary(data.summary);
        localStorage.setItem("summary", data.summary);
      })
      .catch((err) => {
        if (cancelled) return;
        setSummaryError(err.message);
        localStorage.setItem("summary_error", err.message);
      })
      .finally(() => !cancelled && setSummaryLoading(false));
    return () => {
      cancelled = true;
    };
  }, [documentId, summaryLoading]);

  // ✅ NEW STATES
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState("");
  const [sources, setSources] = useState([]);
  const [loading, setLoading] = useState(false);
  const [chatError, setChatError] = useState("");

  // ✅ ASK FUNCTION
  const askQuestion = async () => {
    if (!question.trim() || loading) return;

    try {
      setLoading(true);
      setChatError("");
      setAnswer("");
      setSources([]);

      const data = await apiRequest("/ask", {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
        },
        // With a document id the backend searches the whole PDF (RAG).
        // Older uploads without one fall back to sending the preview text.
        body: JSON.stringify(
          documentId
            ? { document_id: documentId, question }
            : { context: extractedText || "", question }
        ),
      });

      setAnswer(data.answer);
      setSources(data.sources || []);
    } catch (err) {
      console.error("Ask failed:", err);
      setChatError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0f0f0f] text-[#e5e5e5] px-6 py-10">
      <div className="max-w-6xl mx-auto">

        {/* Top */}
        <div className="flex justify-between items-center mb-8">
          <h1 className="text-2xl font-semibold">Dashboard</h1>

          <button
            onClick={() => navigate("/upload")}
            className="bg-yellow-400 text-black px-4 py-2 rounded-md hover:bg-yellow-300"
          >
            Upload New
          </button>
        </div>

        {/* File Info */}
        <div className="bg-[#1a1a1a] border border-[#2a2a2a] p-6 rounded-lg mb-6">
          <h2 className="text-lg font-semibold mb-2">Uploaded File</h2>
          <p className="text-gray-400">{filename || "No file uploaded yet."}</p>
          {documentInfo?.page_count > 0 && (
            <p className="text-sm text-gray-500 mt-1">
              {documentInfo.page_count} page{documentInfo.page_count === 1 ? "" : "s"}
              {documentInfo.chunk_count > 0 && ` · ${documentInfo.chunk_count} searchable sections`}
            </p>
          )}
          {documentInfo?.warnings?.map((warning) => (
            <div key={warning} className="mt-3 bg-yellow-900/30 border border-yellow-700 p-3 rounded-md">
              <p className="text-sm text-yellow-200">{warning}</p>
            </div>
          ))}
        </div>

        {/* Summary */}
        <div className="bg-[#1a1a1a] border border-[#2a2a2a] p-6 rounded-lg mb-6">
          <h2 className="text-lg font-semibold mb-4">Summary</h2>

          {summaryLoading ? (
            <p className="text-gray-400 animate-pulse">
              Generating a summary of the whole document… this can take a few minutes on a slower computer.
            </p>
          ) : summary ? (
            <p className="text-gray-300 whitespace-pre-wrap">{summary}</p>
          ) : summaryError ? (
            <div role="alert" className="bg-red-900/30 border border-red-700 p-4 rounded-md">
              <p className="text-red-300">{summaryError}</p>
            </div>
          ) : (
            <p className="text-gray-400">No summary available.</p>
          )}
        </div>

        {/* Extracted Text */}
        <div className="bg-[#1a1a1a] border border-[#2a2a2a] p-6 rounded-lg mb-6">
          <h2 className="text-lg font-semibold mb-4">
            Extracted Text
            {documentInfo?.text_truncated && (
              <span className="text-sm font-normal text-gray-500"> (preview; questions use the whole PDF)</span>
            )}
          </h2>

          {extractedText ? (
            <div className="bg-[#111] border border-[#2a2a2a] p-4 rounded-md max-h-[300px] overflow-y-auto text-sm text-gray-300 whitespace-pre-wrap">
              {extractedText}
            </div>
          ) : (
            <p className="text-gray-400">
              No readable text found in this PDF.
            </p>
          )}
        </div>

        {/* 🤖 AI CHAT */}
        <div className="bg-[#1a1a1a] border border-[#2a2a2a] p-6 rounded-lg">
          <h2 className="text-lg font-semibold mb-4">Ask from PDF 🤖</h2>

          <input
            type="text"
            placeholder="Ask something..."
            value={question}
            onChange={(e) => setQuestion(e.target.value)}
            onKeyDown={(e) => e.key === "Enter" && askQuestion()}
            className="w-full p-2 mb-3 bg-[#2a2a2a] rounded text-white"
          />

          <button
            onClick={askQuestion}
            disabled={loading || !question.trim()}
            className="bg-blue-500 px-4 py-2 rounded disabled:opacity-50"
          >
            {loading ? "Thinking..." : "Ask"}
          </button>

          {chatError && (
            <div role="alert" className="mt-4 bg-red-900/30 border border-red-700 p-4 rounded">
              <p className="text-red-300">{chatError}</p>
            </div>
          )}

          {answer && (
            <div className="mt-4 bg-[#111] p-4 rounded border border-[#2a2a2a]">
              <p className="text-gray-300 whitespace-pre-wrap">{answer}</p>

              {sources.length > 0 && (
                <div className="mt-4 border-t border-[#2a2a2a] pt-3">
                  <p className="text-sm text-gray-400 mb-2">
                    Sources: {[...new Set(sources.map((s) => s.page))].sort((a, b) => a - b).map((p) => `page ${p}`).join(", ")}
                  </p>
                  <details className="text-sm text-gray-500">
                    <summary className="cursor-pointer hover:text-gray-300">Show excerpts</summary>
                    {sources.map((source, i) => (
                      <blockquote key={i} className="mt-2 border-l-2 border-yellow-400 pl-3">
                        <span className="text-yellow-400">Page {source.page}:</span> {source.excerpt}
                      </blockquote>
                    ))}
                  </details>
                </div>
              )}
            </div>
          )}
        </div>

      </div>
    </div>
  );
}

function readJson(value) {
  try {
    return value ? JSON.parse(value) : null;
  } catch {
    return null;
  }
}
