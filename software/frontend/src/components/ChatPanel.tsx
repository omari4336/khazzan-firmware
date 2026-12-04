import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, apiUrl, getToken } from "../api";

interface Msg { role: "user" | "assistant"; content: string; tools?: string[] }
interface HistoryMsg { role: string; content: string; tool_calls: { name: string }[] | null }

/** Floating chat drawer. Streams Server-Sent Events from POST /api/v1/chat. */
export default function ChatPanel() {
  const { t, i18n } = useTranslation();
  const [open, setOpen] = useState(false);
  const [msgs, setMsgs] = useState<Msg[]>([]);
  const [input, setInput] = useState("");
  const [busy, setBusy] = useState(false);
  const endRef = useRef<HTMLDivElement>(null);
  const loaded = useRef(false);

  useEffect(() => {
    if (!open || loaded.current) return;
    loaded.current = true;
    api<HistoryMsg[]>("/chat/history?limit=40").then((h) => setMsgs(
      h.filter((m) => m.role === "user" || m.role === "assistant").map((m) => ({
        role: m.role as Msg["role"], content: m.content, tools: m.tool_calls?.map((c) => c.name),
      })),
    )).catch(() => undefined);
  }, [open]);
  useEffect(() => { endRef.current?.scrollIntoView({ behavior: "smooth" }); }, [msgs, open]);

  const send = async (text: string) => {
    if (!text.trim() || busy) return;
    setInput("");
    setBusy(true);
    setMsgs((m) => [...m, { role: "user", content: text }, { role: "assistant", content: "", tools: [] }]);
    const patch = (f: (m: Msg) => Msg) => setMsgs((all) => [...all.slice(0, -1), f(all[all.length - 1])]);
    try {
      const res = await fetch(apiUrl("/chat"), {
        method: "POST",
        headers: { "Content-Type": "application/json", Authorization: `Bearer ${getToken()}` },
        body: JSON.stringify({ message: text, language: i18n.language }),
      });
      if (!res.ok || !res.body) throw new Error(String(res.status));
      const reader = res.body.getReader();
      const dec = new TextDecoder();
      let buf = "";
      for (;;) {
        const { value, done } = await reader.read();
        if (done) break;
        buf += dec.decode(value, { stream: true });
        let i;
        while ((i = buf.indexOf("\n\n")) >= 0) {
          const line = buf.slice(0, i).trim();
          buf = buf.slice(i + 2);
          if (!line.startsWith("data:")) continue;
          const ev = JSON.parse(line.slice(5));
          if (ev.type === "text") patch((m) => ({ ...m, content: m.content + ev.delta }));
          else if (ev.type === "tool") patch((m) => ({ ...m, tools: [...(m.tools ?? []), ev.name] }));
          else if (ev.type === "error") patch((m) => ({ ...m, content: m.content || t("chat.error") }));
        }
      }
    } catch {
      patch((m) => ({ ...m, content: t("chat.error") }));
    } finally {
      setBusy(false);
    }
  };

  const clear = async () => {
    await api("/chat/history", { method: "DELETE" }).catch(() => undefined);
    setMsgs([]);
  };

  const submit = (e: FormEvent) => { e.preventDefault(); send(input); };
  const examples = t("chat.examples", { returnObjects: true }) as string[];

  return (
    <>
      {!open && (
        <button onClick={() => setOpen(true)}
          className="chat-launcher fixed bottom-5 end-5 z-30 flex items-center gap-2 rounded-full bg-brand-700 px-5 py-3 font-semibold text-white shadow-lg hover:bg-brand-800">
          💬 {t("chat.open")}
        </button>
      )}
      {open && (
        <div role="dialog" aria-modal="true" aria-label={t("chat.title")} className="chat-panel fixed inset-0 z-40 flex flex-col bg-white sm:inset-auto sm:bottom-5 sm:end-5 sm:h-[600px] sm:max-h-[85dvh] sm:w-[400px] sm:rounded-2xl sm:shadow-2xl sm:ring-1 sm:ring-slate-200">
          <div className="flex items-center gap-2 border-b border-slate-200 px-4 py-3">
            <span className="text-xl">💧</span>
            <h2 className="me-auto font-semibold">{t("chat.title")}</h2>
            <button className="text-xs text-slate-500 hover:text-slate-800" onClick={clear}>{t("chat.clear")}</button>
            <button className="rounded-lg px-2 py-1 text-xl leading-none text-slate-500 hover:bg-slate-100" onClick={() => setOpen(false)} aria-label={t("common.close")}>×</button>
          </div>
          <div className="chat-runtime-note">{i18n.language === "ar" ? "المساعد يعتمد على إعداد الخادم. تشغيل النماذج والبيانات الحقيقية غير مؤكد." : "Assistant availability depends on the server. Live model integration is not verified."}</div>
          <div className="flex-1 space-y-3 overflow-y-auto p-4">
            {msgs.length === 0 && (
              <div className="space-y-3 text-sm text-slate-600">
                <p>{t("chat.empty")}</p>
                <div className="flex flex-wrap gap-2">
                  {examples.map((x) => <button key={x} className="rounded-full bg-brand-50 px-3 py-1.5 text-brand-800" onClick={() => send(x)}>{x}</button>)}
                </div>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`flex ${m.role === "user" ? "justify-start" : "justify-end"}`}>
                <div className={`max-w-[85%] rounded-2xl px-3 py-2 text-sm leading-relaxed whitespace-pre-wrap ${m.role === "user" ? "bg-brand-700 text-white" : "bg-slate-100 text-slate-800"}`}
                  dir="auto">
                  {m.tools && m.tools.length > 0 && (
                    <div className="mb-1 flex flex-wrap gap-1">
                      {m.tools.map((n, k) => <span key={k} className="rounded bg-white/70 px-1.5 py-0.5 font-mono text-[10px] text-slate-500" dir="ltr">⚙ {n}</span>)}
                    </div>
                  )}
                  {m.content || (busy && i === msgs.length - 1 ? <span className="animate-pulse text-slate-500">{t("chat.thinking")}</span> : "")}
                </div>
              </div>
            ))}
            <div ref={endRef} />
          </div>
          <form onSubmit={submit} className="flex gap-2 border-t border-slate-200 p-3 pb-[max(0.75rem,env(safe-area-inset-bottom))]">
            <input className="input" value={input} onChange={(e) => setInput(e.target.value)} placeholder={t("chat.placeholder")} dir="auto" />
            <button className="btn-primary shrink-0" disabled={busy || !input.trim()}>{t("chat.send")}</button>
          </form>
        </div>
      )}
    </>
  );
}
