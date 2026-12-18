"""Offline stand-in for an LLM: routes by keywords (Jordanian dialect, MSA, English), calls the same
tools, and writes the answer only from tool results. Used by the tests and when no API key is set.
It is NOT a language model: the chat evaluation reports which provider produced the numbers."""
from __future__ import annotations

import re

from .knowledge import normalize_arabic
from .providers import LLMProvider, call_tool

# order matters: the first matching rules decide the tools (several may match)
ROUTES: list[tuple[str, list[str]]] = [
    ("search_knowledge_base", [
        "كيف", "شلون", "ليش", "لماذا", "شو معنى", "ما معنى", "شو يعني", "ماذا يعني", "نصيحه", "نصايح", "نصائح",
        "نظف", "تنظيف", "تعقيم", "عقم", "كلور", "عوامه", "طوافه", "فايض", "فائض", "تسريب", "بسرب", "يسرب", "تسرب",
        "وفر", "توفير", "اوفر", "اقتصد", "سيفون", "نياجرا", "why", "what does", "what is a", "tips", "clean",
        "disinfect", "float", "overflow", "leak", "save water", "saving", "meaning", "explain", "how does",
        "how do i", "how to", "how can", "how should",
        "شو هو", "ما هو", "طريقه", "خطوات", "دقه التوقع", "accurate", "accuracy"]),
    ("get_usage_summary", [
        "صرفنا", "صرف", "استهلاك", "استهلكنا", "استهلكت", "قديش بنصرف", "كم نستهلك", "usage", "consum", "used",
        "how much do we use", "how much did we use", "did we use", "do we use", "we used", "spent", "per person", "للشخص", "لكل شخص"]),
    ("get_supply_schedule", [
        "دور المي", "دور المياه", "دور الميه", "بتيجي المي", "متى تاتي المياه", "موعد المياه", "موعد وصول",
        "اجت المي", "وصلت المي", "وصول المياه", "next water", "water day", "supply", "when does the water come",
        "water come", "مواعيد"]),
    ("get_forecast", [
        "تخلص", "بتخلص", "تنفد", "تنفذ", "بتكفي", "يكفي", "تكفي", "بيكفي", "تكفينا", "بتكفينا", "متى يفرغ", "يفرغ", "يفضى",
        "توقع", "run out", "last", "empty", "forecast", "enough", "how long"]),
    ("get_current_level", [
        "قديش ضايل", "كم ضايل", "قديش في مي", "كم في مي", "قديش المي", "مستوى", "كميه", "كم لتر", "قديش لتر",
        "ضايل", "باقي", "المتبقي", "الخزان مليان", "مليان", "ممتلئ", "level", "how much water", "left in",
        "full", "percent", "litres", "liters"]),
    ("get_alerts", [
        "تنبيه", "تنبيهات", "انذار", "اشعار", "تحذير", "alert", "warning", "notification", "any problem", "مشكله",
        "مشاكل"]),
    ("get_device_status", [
        "جهاز", "الحساس", "حساس", "واي فاي", "وايفاي", "wifi", "wi-fi", "بطاريه", "شحن", "اشاره", "متصل", "device",
        "sensor", "battery", "signal", "offline", "online", "connected"]),
]
ARABIC = re.compile(r"[؀-ۿ]")


def detect_lang(s: str) -> str:
    return "ar" if ARABIC.search(s) else "en"


def route(message: str) -> list[str]:
    m = normalize_arabic(message) + " "
    picked = []
    for tool, words in ROUTES:
        if any(normalize_arabic(w) in m for w in words):
            picked.append(tool)
    # specific intents win over the generic "how much water" level match
    if "get_current_level" in picked and ({"get_usage_summary", "get_forecast"} & set(picked)):
        picked.remove("get_current_level")
    # a "how do I ..." question is about the guides, not the live numbers
    if "search_knowledge_base" in picked and len(picked) > 1:
        live = [p for p in picked if p != "search_knowledge_base"]
        if any(normalize_arabic(w) in m for w in ("كيف", "how do", "how to", "how can", "ليش", "why", "نصائح", "tips",
                                                  "شو معنى", "ما معنى", "شو يعني", "ماذا يعني", "what does")):
            picked = ["search_knowledge_base"]
        else:
            picked = live[:2]
    return picked[:2]


def _day(t: dict | None, lang: str) -> str:
    if not t:
        return "غير معروف" if lang == "ar" else "unknown"
    return f"{t['weekday_ar' if lang == 'ar' else 'weekday_en']} {t['local_time']}"


def answer(tool: str, res: dict, lang: str) -> str:
    ar = lang == "ar"
    if "error" in res:
        return "ما قدرت أجيب البيانات." if ar else "I could not get that data."
    tanks = res.get("tanks")
    if tanks == []:
        return ("ما في خزانات مسجّلة بحسابك. أضفها من صفحة الإعداد." if ar
                else "There are no tanks on your account yet. Add them on the Setup page.")
    lines = []
    if tool == "get_current_level":
        for t in tanks:
            if "fill_pct" not in t:
                lines.append(f"{t['household']}: " + ("ما وصلت قراءات بعد." if ar else "no readings yet."))
            else:
                lines.append(f"{t['household']}: {t['fill_pct']}% ({t['volume_l']} لتر من {t['capacity_l']})" if ar else
                             f"{t['household']}: {t['fill_pct']}% ({t['volume_l']} L of {t['capacity_l']} L)")
    elif tool == "get_forecast":
        for t in tanks:
            if "hours_to_empty" not in t:
                lines.append(f"{t['household']}: " + ("ما في توقع بعد." if ar else "no forecast yet."))
                continue
            s = (f"{t['household']}: المي بتكفي تقريباً {t['hours_to_empty']} ساعة (لحد {_day(t['empty_at'], lang)})."
                 if ar else f"{t['household']}: water lasts about {t['hours_to_empty']} h (until {_day(t['empty_at'], lang)}).")
            if t.get("next_supply"):
                s += (f" دور المي الجاي: {_day(t['next_supply'], lang)}." if ar
                      else f" Next water day: {_day(t['next_supply'], lang)}.")
            if t.get("runs_out_before_supply") is True:
                s += " ⚠️ ممكن تخلص قبل الدور، خففوا الاستهلاك." if ar else " ⚠️ It may run out before then: use less."
            elif t.get("runs_out_before_supply") is False:
                s += " ✓ بتكفي لحد الدور." if ar else " ✓ It should last until then."
            lines.append(s)
    elif tool == "get_alerts":
        if not res["alerts"]:
            return "ما في تنبيهات مفتوحة، كل شي تمام." if ar else "No open alerts, all good."
        for a in res["alerts"][:5]:
            lines.append(f"- {a['household']} ({_day(a['created'], lang)}): {a['message']}")
    elif tool == "get_usage_summary":
        for t in tanks:
            if t["used_l"] is None:
                lines.append(f"{t['household']}: " + ("ما في بيانات كافية." if ar else "not enough data."))
            else:
                lines.append(f"{t['household']}: صرفتوا {t['used_l']} لتر، يعني {t['per_day_l']} لتر باليوم "
                             f"({t['per_person_day_l']} لتر للشخص)." if ar else
                             f"{t['household']}: {t['used_l']} L used, {t['per_day_l']} L per day "
                             f"({t['per_person_day_l']} L per person).")
    elif tool == "get_supply_schedule":
        for t in tanks:
            s = f"{t['household']}: "
            if t["supply_ongoing"]:
                s += "المي واصلة هلأ. " if ar else "water is arriving now. "
            s += (f"الدور الجاي المتوقع {_day(t['next_supply_estimate'], lang)}." if ar
                  else f"next expected water day {_day(t['next_supply_estimate'], lang)}.")
            lines.append(s)
    elif tool == "get_device_status":
        for d in res["devices"]:
            st = ({"online": "متصل", "sleeping": "في وضع السكون", "offline": "غير متصل"} if ar
                  else {"online": "online", "sleeping": "in deep sleep", "offline": "offline"})[d["status"]]
            lines.append(f"{d['device_uid']} ({d['household']}): {st}, RSSI {d['wifi_rssi_dbm']} dBm, "
                         + (f"بطارية {d['battery_mv']} mV" if ar else f"battery {d['battery_mv']} mV")
                         + (" ⚠️" if d["battery_low"] else ""))
        if not lines:
            return "ما في أجهزة مسجّلة." if ar else "No devices registered."
    elif tool == "search_knowledge_base":
        r = res.get("results") or []
        if not r:
            return "ما لقيت معلومات عن هالموضوع." if ar else "I found nothing about that."
        top = r[0]
        body = "\n".join(ln for ln in top["text"].splitlines() if ln.strip())[:600]
        intro = "من دليل خزّان" if ar else "From the Khazzan guide (Arabic)"
        return f"{intro} — {top['title']}:\n{body}"
    return "\n".join(lines)


QUALITY_WORDS = ["ريحه", "ريحتها", "لونها", "طعمها", "طعم", "عكر", "نشربها", "نشرب", "صالحه للشرب", "تلوث", "ملوث",
                 "smell", "taste", "colour", "color", "safe to drink", "drinkable", "contamin"]
SAFETY = {
    "ar": "إذا لون المي أو ريحتها أو طعمها متغيّر، لا تشربوها. تواصلوا مع سلطة المياه أو مختص أو مختبر مياه معتمد "
          "ليفحصها. وبعدين نظّفوا وعقّموا الخزان (اسألني: كيف بنظف الخزان؟).",
    "en": "If the water's colour, smell or taste has changed, don't drink it. Contact the Water Authority of Jordan "
          "or a qualified professional / accredited lab to test it, then clean and disinfect the tank.",
}

OFF_TOPIC = {
    "ar": "عذراً، أنا مساعد خزّان وبقدر أساعدك بس بأسئلة خزانات المي والاستهلاك والتنبيهات. اسألني مثلاً: قديش ضايل مي؟",
    "en": "Sorry, I'm the Khazzan assistant and can only help with your water tanks, usage and alerts. "
          "Try: how much water is left?",
}


class MockProvider(LLMProvider):
    name = "mock:keyword-router"

    def run(self, system, history, user_message, tools, execute):
        lang = detect_lang(user_message)
        specs = {t["name"]: t for t in tools}
        if any(normalize_arabic(w) in normalize_arabic(user_message) for w in QUALITY_WORDS):
            yield {"type": "text", "delta": SAFETY[lang]}
            return
        picked = route(user_message)
        if not picked:
            yield {"type": "text", "delta": OFF_TOPIC[lang]}
            return
        parts = []
        for name in picked:
            args = {"query": user_message} if name == "search_knowledge_base" else (
                {"period": "month" if any(w in user_message.lower() for w in ("شهر", "month")) else
                 "day" if any(w in user_message.lower() for w in ("اليوم", "today", "day", "يوم")) else "week"}
                if name == "get_usage_summary" else {})
            res, _ = call_tool(specs, execute, name, args)
            yield {"type": "tool", "name": name, "args": args, "result": res}
            parts.append(answer(name, res, lang))
        text = "\n\n".join(parts)
        for k in range(0, len(text), 40):           # stream like a model would
            yield {"type": "text", "delta": text[k:k + 40]}
