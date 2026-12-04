import { useNavigate } from "react-router-dom";
import { useState } from "react";
import { apiRequest } from "../api";

export default function Upload() {
  const navigate = useNavigate();
  const [file, setFile] = useState(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  const handleFileChange = (e) => {
    const selected = e.target.files[0] || null;
    setError("");
    if (selected && !selected.name.toLowerCase().endsWith(".pdf")) {
      setFile(null);
      setError("Please choose a PDF file.");
      return;
    }
    setFile(selected);
  };

  const handleUpload = async () => {
    if (!file) {
      setError("Please select a PDF first.");
      return;
    }

    const formData = new FormData();
    formData.append("file", file);

    try {
      setLoading(true);
      setError("");

      // The summary is generated afterwards on the dashboard, so uploads return quickly.
      const data = await apiRequest("/upload-pdf?summarize=false", {
        method: "POST",
        body: formData,
      });

      localStorage.setItem("filename", data.filename || "");
      localStorage.setItem("extracted_text", data.extracted_text || "");
      localStorage.setItem("summary", data.summary || "");
      localStorage.setItem("summary_error", data.summary_error || "");
      localStorage.setItem("document_id", data.document_id || "");
      localStorage.setItem(
        "document_info",
        JSON.stringify({
          page_count: data.page_count,
          chunk_count: data.chunk_count,
          text_truncated: data.text_truncated,
          warnings: data.warnings || [],
        })
      );

      navigate("/dashboard");
    } catch (err) {
      console.error("Upload failed:", err);
      setError(err.message);
    } finally {
      setLoading(false);
    }
  };

  return (
    <div className="min-h-screen bg-[#0f0f0f] flex items-center justify-center">
      <div className="bg-[#1a1a1a] border border-[#2a2a2a] p-10 rounded-lg w-full max-w-md text-[#e5e5e5]">
        <h2 className="text-xl font-semibold mb-6 text-center">Upload PDF</h2>

        <input
          type="file"
          accept=".pdf"
          onChange={handleFileChange}
          className="w-full mb-6 text-sm text-gray-300"
        />

        {file && (
          <p className="text-sm text-gray-400 mb-4">{file.name}</p>
        )}

        {error && (
          <div role="alert" className="bg-red-900/30 border border-red-700 p-3 rounded-md mb-4">
            <p className="text-sm text-red-300">{error}</p>
          </div>
        )}

        <button
          onClick={handleUpload}
          disabled={loading}
          className="w-full bg-yellow-400 text-black py-2 rounded-md hover:bg-yellow-300 disabled:opacity-50"
        >
          {loading ? "Uploading..." : "Continue"}
        </button>
      </div>
    </div>
  );
}