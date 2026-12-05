import { useEffect, useState } from "react";
import Icon from "../../components/Icon";
import { useToast } from "../../components/toastContext";

export default function CopyButton({ text, label = "Copy", compact = false }) {
  const toast = useToast();
  const [copied, setCopied] = useState(false);

  useEffect(() => {
    if (!copied) return;
    const t = setTimeout(() => setCopied(false), 1800);
    return () => clearTimeout(t);
  }, [copied]);

  async function copy() {
    try {
      await navigator.clipboard.writeText(text);
      setCopied(true);
    } catch {
      toast.error("Couldn't copy", "Your browser blocked clipboard access.");
    }
  }

  return (
    <button
      type="button"
      onClick={copy}
      className={`btn btn-ghost ${compact ? "h-7 rounded-md px-2 text-xs" : "btn-sm"}`}
      aria-label={label}
      title={label}
    >
      <Icon name={copied ? "check" : "copy"} size={compact ? 13 : 15} className={copied ? "text-success" : ""} />
      {copied ? "Copied" : compact ? "Copy" : label}
    </button>
  );
}
