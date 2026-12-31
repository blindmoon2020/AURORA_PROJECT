/* Shared 11-language switcher & RTL/LTR manager for AURORA site/ pages */
(function () {
  const LANGS = {
    fa: { label: "فارسی (FA)", dir: "rtl" },
    en: { label: "English (EN)", dir: "ltr" },
    ar: { label: "العربية (AR)", dir: "rtl" },
    fr: { label: "Français (FR)", dir: "ltr" },
    de: { label: "Deutsch (DE)", dir: "ltr" },
    es: { label: "Español (ES)", dir: "ltr" },
    it: { label: "Italiano (IT)", dir: "ltr" },
    ru: { label: "Русский (RU)", dir: "ltr" },
    tr: { label: "Türkçe (TR)", dir: "ltr" },
    ja: { label: "日本語 (JA)", dir: "ltr" },
    zh: { label: "中文 (ZH)", dir: "ltr" }
  };

  function applyLang(code) {
    const cfg = LANGS[code] || LANGS.fa;
    document.documentElement.lang = code;
    document.documentElement.dir = cfg.dir;
    try { localStorage.setItem("aurora_lang", code); } catch (_) {}
  }

  window.AURORA_I18N = { LANGS, applyLang };

  document.addEventListener("DOMContentLoaded", function () {
    let saved = "fa";
    try { saved = localStorage.getItem("aurora_lang") || "fa"; } catch (_) {}
    applyLang(saved);
    if (!document.getElementById("auroraLangBar")) {
      const sel = document.createElement("select");
      sel.id = "auroraLangBar";
      sel.setAttribute("aria-label", "Language");
      sel.style.cssText = "position:fixed;bottom:14px;right:14px;z-index:9999;padding:6px 10px;border-radius:8px;background:#131a2e;color:#f1f5f9;border:1px solid rgba(148,163,184,0.3);font-size:13px;";
      Object.entries(LANGS).forEach(([k, v]) => {
        const opt = document.createElement("option");
        opt.value = k;
        opt.textContent = v.label;
        if (k === saved) opt.selected = true;
        sel.appendChild(opt);
      });
      sel.addEventListener("change", () => applyLang(sel.value));
      document.body.appendChild(sel);
    }
  });
})();
