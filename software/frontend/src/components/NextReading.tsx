import { useEffect, useState } from "react";
import { useTranslation } from "react-i18next";
import type { Status } from "../api";
import { fmtDateTime } from "../format";
import { nextEstimate, observe, startWatch, type Watch } from "../nextReading";
import Icon from "./Icon";
import "./NextReading.css";

type Props = {
  status: Status;
  failed: boolean;
  onFollowing: (active: boolean) => void;
};

export default function NextReading({ status, failed, onFollowing }: Props) {
  const { i18n } = useTranslation();
  const ar = i18n.language === "ar";
  const [now, setNow] = useState(Date.now);
  const [watch, setWatch] = useState<Watch>({ phase: "idle" });
  const waiting = watch.phase === "waiting";
  const received = watch.phase === "received";
  const latest = status.latest;
  const estimate = nextEstimate(latest, now, status.devices.length);
  const offline = status.devices.every(d => d.status === "offline" || (!d.status && d.online === false));

  useEffect(() => {
    const tick = () => setNow(Date.now());
    const timer = window.setInterval(tick, 1000);
    document.addEventListener("visibilitychange", tick);
    return () => {
      window.clearInterval(timer);
      document.removeEventListener("visibilitychange", tick);
    };
  }, []);

  useEffect(() => {
    if (!waiting || failed) return;
    const updated = observe(watch, latest, Date.now());
    if (updated.phase === "received") {
      setWatch(updated);
      onFollowing(false);
    }
  }, [watch, waiting, latest, failed, onFollowing]);

  function toggle() {
    const start = watch.phase === "idle";
    setWatch(start ? startWatch(latest, Date.now()) : { phase: "idle" });
    onFollowing(start);
  }

  const message = received
    ? (ar ? "وصلت قراءة جديدة" : "New reading received")
    : failed ? (ar ? "تعذّر تحديث البيانات" : "Could not refresh data")
    : offline ? (ar ? "بانتظار اتصال الجهاز" : "Waiting for device contact")
    : estimate === "due" ? (ar ? "تجاوزنا الموعد التقديري" : "Past the estimated time")
    : estimate ? (ar ? "القياس القادم تقريباً خلال" : "Next measurement in about")
    : (ar ? "موعد القياس غير متاح" : "Next measurement time unavailable");

  const action = received ? (ar ? "إغلاق" : "Dismiss")
    : waiting ? (ar ? "إلغاء المتابعة" : "Stop watching")
    : (ar ? "متابعة القياس القادم" : "Watch next reading");

  return <div className="next-reading" data-phase={watch.phase}>
    <div className="next-reading-copy">
      <div className="next-reading-line">
        <Icon name={received ? "check" : "clock"} size={17}/>
        <span role="status" aria-atomic="true">{message}
          {received && <bdi> · {fmtDateTime(watch.ts, { second: "2-digit" })}</bdi>}
        </span>
        {!received && !failed && !offline && estimate && estimate !== "due" &&
          <bdi dir="ltr" role="timer" aria-live="off" className="next-reading-time">{estimate}</bdi>}
      </div>
      {waiting && <small>{ar ? "المتابعة مفعّلة هنا حتى وصول قياس جديد. أبقِ الصفحة مفتوحة."
        : "Watching for a new measurement. Keep this page open."}</small>}
    </div>
    <button className="btn-ghost" type="button" onClick={toggle}>
      <Icon name={watch.phase === "idle" ? "bell" : "close"} size={16}/>{action}
    </button>
  </div>;
}
