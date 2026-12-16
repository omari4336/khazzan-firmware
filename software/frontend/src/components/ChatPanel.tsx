import { useEffect, useRef, useState, type FormEvent } from "react";
import { useTranslation } from "react-i18next";
import { api, apiUrl, getToken } from "../api";
import Icon from "./Icon";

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
        <button onClick={() => setOpen(true)} className="chat-launcher">
          <Icon name="spark" size={18} />{t("chat.open")}
        </button>
      )}
      {open && (
        <div role="dialog" aria-modal="true" aria-label={t("chat.title")} className="chat-panel">
          <div className="chat-head">
            <span className="chat-mark"><Icon name="drop" size={18} /></span>
            <h2>{t("chat.title")}</h2>
            <button className="chat-clear" onClick={clear}>{t("chat.clear")}</button>
            <button className="icon-button" onClick={() => setOpen(false)} aria-label={t("common.close")}><Icon name="close" size={18} /></button>
          </div>
          <div className="chat-runtime-note">{i18n.language === "ar" ? "المساعد يعتمد على إعداد الخادم. تشغيل النماذج والبيانات الحقيقية غير مؤكد." : "Assistant availability depends on the server. Live model integration is not verified."}</div>
          <div className="chat-body">
            {msgs.length === 0 && (
              <div className="chat-empty">
                <p>{t("chat.empty")}</p>
                <div className="chat-suggestions">
                  {examples.map((x) => <button key={x} className="chat-chip" onClick={() => send(x)}>{x}</button>)}
                </div>
              </div>
            )}
            {msgs.map((m, i) => (
              <div key={i} className={`chat-row ${m.role}`}>
                <div className="chat-bubble"
                  dir="auto">
                  {m.tools && m.tools.length > 0 && (
                    <div className="chat-tools">
                      {m.tools.map((n, k) => <span key={k} dir="ltr">{n}</span>)}
                    </div>
                  )}
                  {m.content || (busy && i === msgs.length - 1 ? <span className="chat-thinking">{t("chat.thinking")}</span> : "")}
                </div>
              </div>
            ))}
            <div ref={endRef} />
          </div>
          <form onSubmit={submit} className="chat-form">
            <input className="input" value={input} onChange={(e) => setInput(e.target.value)} placeholder={t("chat.placeholder")} dir="auto" />
            <button className="btn-primary shrink-0" disabled={busy || !input.trim()}>{t("chat.send")}</button>
          </form>
        </div>
      )}
    </>
  );
}
