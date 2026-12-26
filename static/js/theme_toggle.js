/**
 * Global Uniform Top Navigation Bar & Bright / Dark Theme Controller
 * Renders a consistent, uniform top buttons bar across all YugAstro pages
 * and manages Bright / Dark theme switching + comfortable readable fonts.
 */
(function () {
  var LEGACY_DARK = { cosmic: 1, luxury: 1, cyberpunk: 1, aurora: 1, sunset: 1, mandala: 1, twilight: 1, dark: 1 };
  var LEGACY_BRIGHT = { bright: 1, light: 1, solar: 1 };

  function normalizeTheme(raw) {
    if (!raw) return 'dark';
    var key = String(raw).toLowerCase().trim();
    if (LEGACY_BRIGHT[key]) return 'bright';
    if (LEGACY_DARK[key]) return 'dark';
    return 'dark';
  }

  function injectToggleCoreCSS() {
    var existing = document.getElementById('bdToggleCoreStyle');
    if (existing) {
      if (document.head && existing.parentNode === document.head && document.head.lastElementChild !== existing) {
        document.head.appendChild(existing);
      }
      return;
    }
    var st = document.createElement('style');
    st.id = 'bdToggleCoreStyle';
    st.textContent =
      ':root,[data-theme="bright"],[data-theme="dark"]{--font-te:"Noto Sans Telugu","Plus Jakarta Sans",system-ui,-apple-system,sans-serif;--font-en:"Plus Jakarta Sans",system-ui,-apple-system,sans-serif}' +

      /* Uniform Top Buttons Bar (Stationary at top of page across all routes) */
      '.home-thraitha-topbar,.yug-uniform-topbar,header.topbar,.top-control-bar-wrapper{position:relative!important;top:auto!important;bottom:auto!important}' +
      '.home-thraitha-topbar,.yug-uniform-topbar{width:calc(100% - 16px);max-width:1220px;margin:8px auto 12px auto;padding:10px 12px;border-radius:18px;background:linear-gradient(165deg,rgba(13,20,42,0.95),rgba(5,8,19,0.98));border:1px solid rgba(251,191,36,0.44);box-shadow:inset 0 1px 0 rgba(254,240,138,0.14),0 12px 32px rgba(0,0,0,0.44);backdrop-filter:blur(14px);-webkit-backdrop-filter:blur(14px);z-index:2000;box-sizing:border-box;flex:0 0 auto;align-self:center;font-family:"Noto Sans Telugu","Plus Jakarta Sans",system-ui,-apple-system,sans-serif}' +
      '.ht-top-bd-row{display:grid;grid-template-columns:minmax(0,1fr) auto minmax(0,1fr);align-items:center;gap:10px;margin-bottom:9px;padding:2px 2px}' +
      '.yug-row0-left{display:flex;align-items:center;flex-wrap:wrap;gap:6px;justify-self:start;min-width:0}' +
      '.yug-row0-right{display:flex;align-items:center;justify-content:flex-end;flex-wrap:wrap;gap:6px;justify-self:end}' +
      '.ht-center-brand{display:inline-flex;align-items:center;justify-content:center;gap:10px;justify-self:center;text-align:center}' +
      '.ht-logo-badge{display:inline-flex;align-items:center;justify-content:center;width:36px;height:36px;padding:3px;border-radius:50%;background:rgba(255,255,255,0.08);border:1.5px solid rgba(251,191,36,0.52);box-shadow:0 0 12px rgba(251,191,36,0.28);flex-shrink:0}' +
      '.ht-center-logo{height:28px;width:28px;object-fit:contain;border-radius:50%;display:block}' +
      '.ht-center-title{font-size:clamp(1.08rem,2.15vw,1.5rem);font-weight:900;letter-spacing:0.2px;background:linear-gradient(135deg,#fffbeb 0%,#fde047 52%,#f59e0b 100%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;filter:drop-shadow(0 2px 10px rgba(251,191,36,0.25));line-height:1.2!important;white-space:nowrap}' +
      '[data-theme="bright"] .ht-logo-badge{background:rgba(254,243,199,0.92);border-color:rgba(217,119,6,0.55);box-shadow:0 2px 8px rgba(217,119,6,0.18)}' +
      '[data-theme="bright"] .ht-center-title{background:linear-gradient(135deg,#78350f 0%,#b45309 55%,#d97706 100%);-webkit-background-clip:text;background-clip:text;-webkit-text-fill-color:transparent;filter:none}' +
      '.yug-page-extras{display:inline-flex;align-items:center;flex-wrap:wrap;gap:6px}' +
      '.yug-page-extras:empty{display:none}' +
      '.yug-page-extras .language-switcher{position:relative!important;width:auto!important;flex:0 0 auto!important}' +
      '.yug-page-extras .lang-options{display:none!important;position:absolute!important;top:calc(100% + 6px)!important;left:0!important;right:auto!important;min-width:155px;background:#0f172a!important;border:1.5px solid #0d9488!important;border-radius:12px!important;padding:6px!important;z-index:99999!important;flex-direction:column!important;gap:4px!important;box-shadow:0 12px 30px rgba(0,0,0,0.65)!important}' +
      '.yug-page-extras .language-switcher.expanded .lang-options{display:flex!important;opacity:1!important;pointer-events:auto!important}' +
      '.yug-page-extras .lang-options .lang-btn{color:#ffffff!important;text-decoration:none!important;padding:6px 10px!important;border-radius:8px!important;display:block!important;font-size:12.5px!important;font-weight:700!important}' +
      '.ht-brand-pill{font-size:12px;font-weight:800;color:#fde68a;display:inline-flex;align-items:center;gap:6px;letter-spacing:0.25px}' +
      '.yug-home-pill,.yug-extra-btn{text-decoration:none!important;display:inline-flex!important;align-items:center;justify-content:center;gap:5px;padding:6px 13px;border-radius:999px;font-size:12px;font-weight:800;cursor:pointer;white-space:nowrap;transition:all .16s ease;font-family:inherit;line-height:1.2!important}' +
      '.yug-home-pill{background:linear-gradient(135deg,#fde047,#d97706)!important;color:#09090b!important;border:1px solid #fef08a!important;box-shadow:0 2px 10px rgba(245,158,11,0.34)}' +
      '.yug-home-pill:hover{transform:translateY(-1px);filter:brightness(1.06)}' +
      '.yug-extra-btn{background:rgba(30,41,59,0.92)!important;color:#e2e8f0!important;border:1px solid rgba(251,191,36,0.45)!important}' +
      '.yug-extra-btn:hover{background:rgba(251,191,36,0.2)!important;color:#fde047!important}' +

      /* Row 1: 8 Feature Tabs — Even Full-Width Distribution */
      '.ht-tab-bar{width:100%;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:stretch;gap:5px;background:rgba(255,255,255,0.045);padding:5px;border-radius:12px;border:1px solid rgba(255,255,255,0.09);box-sizing:border-box}' +
      '.ht-tab-btn,.ht-live-btn,.ht-qc-btn{text-decoration:none!important;text-decoration-line:none!important;display:inline-flex;align-items:center;justify-content:center;text-align:center;gap:4px;white-space:nowrap;font-weight:700;transition:transform .16s ease,box-shadow .16s ease,background .16s ease,border-color .16s ease;cursor:pointer;line-height:1.2!important;font-family:inherit;box-sizing:border-box}' +
      '.ht-tab-btn{flex:1 0 auto;min-height:33px;padding:6px 8px;border-radius:9px;font-size:11.6px;color:#e2e8f0!important;background:rgba(24,35,68,0.8);border:1px solid rgba(255,255,255,0.13)}' +
      '.ht-tab-btn:hover,.ht-tab-btn.ht-tab-highlight,.ht-tab-btn.active,.ht-tab-btn.is-current{background:linear-gradient(135deg,#f5c542,#d97706)!important;color:#0f172a!important;border-color:#fef08a!important;box-shadow:0 2px 10px rgba(245,197,66,0.35);transform:translateY(-1px)}' +

      /* Row 2: Live + 3 Chakras + Reference Hubs — Matching Full-Width Tray */
      '.ht-quick-bar{width:100%;display:flex;flex-wrap:wrap;justify-content:space-between;align-items:stretch;gap:6px;margin-top:7px;background:rgba(255,255,255,0.03);padding:5px;border-radius:12px;border:1px solid rgba(255,255,255,0.08);box-sizing:border-box}' +
      '.ht-live-btn{flex:1 0 auto;min-height:32px;padding:5px 11px;border-radius:9px;font-size:11.8px;font-weight:800;letter-spacing:0.4px;background:linear-gradient(135deg,#fde047,#d97706)!important;border:1.5px solid #fef08a!important;color:#09090b!important;box-shadow:0 0 12px rgba(245,197,66,0.42)}' +
      '.ht-live-btn:hover{transform:translateY(-1px);box-shadow:0 0 16px rgba(245,197,66,0.65)}' +
      '@keyframes htLivePulse{0%{box-shadow:0 0 0 0 rgba(0,0,0,0.88);transform:scale(1)}65%{box-shadow:0 0 0 7px rgba(0,0,0,0);transform:scale(1.12)}100%{box-shadow:0 0 0 0 rgba(0,0,0,0);transform:scale(1)}}' +
      '.ht-live-dot{width:9px;height:9px;border-radius:50%;background:#000000;border:1px solid rgba(255,255,255,0.35);display:inline-block;flex-shrink:0;animation:htLivePulse 1.4s infinite}' +
      '.ht-qc-btn{flex:1 0 auto;min-height:32px;border:1.5px solid rgba(245,197,66,0.52);background:rgba(18,29,60,0.94);border-radius:9px;padding:5px 10px;font-size:11.8px;font-weight:800}' +
      '.ht-qc-btn.ht-qc-kala{border-color:rgba(56,189,248,0.65);color:#bae6fd!important}' +
      '.ht-qc-btn.ht-qc-karma{border-color:rgba(245,197,66,0.65);color:#fde68a!important}' +
      '.ht-qc-btn.ht-qc-guna{border-color:rgba(52,211,153,0.65);color:#a7f3d0!important}' +
      '.ht-qc-btn.ht-qc-dwadasa{border-color:rgba(192,132,252,0.72);color:#e9d5ff!important}' +
      '.ht-qc-btn.ht-qc-lagnalu{border-color:rgba(129,140,248,0.75);color:#c7d2fe!important}' +
      '.ht-qc-btn.ht-qc-nakshatralu{border-color:rgba(244,114,182,0.75);color:#fbcfe8!important}' +
      '.ht-qc-btn.ht-qc-prasna{border-color:rgba(251,146,60,0.75);color:#fed7aa!important}' +
      '.ht-qc-btn:hover,.ht-qc-btn.active,.ht-qc-btn.is-current{background:linear-gradient(135deg,#f5c542,#d97706)!important;color:#0f172a!important;border-color:#fef08a!important;box-shadow:0 2px 10px rgba(245,197,66,0.35);transform:translateY(-1px)}' +

      /* Bright / Dark Segmented Control */
      '.global-top-bd-strip{width:100%;max-width:1240px;margin:6px auto 8px auto;padding:0 12px;display:flex!important;justify-content:flex-end;align-items:center;position:relative;z-index:9999;box-sizing:border-box}' +
      '.top-bd-inline{display:inline-flex!important;align-items:center;flex:0 0 auto!important;position:relative;z-index:10}' +
      '.top-bd-toggle{display:inline-flex!important;align-items:center;gap:4px;padding:3px;border-radius:999px;background:rgba(15,23,42,0.95)!important;border:1px solid rgba(251,191,36,0.52)!important;box-shadow:0 4px 14px rgba(0,0,0,0.3);flex:0 0 auto!important;width:auto!important;position:relative;z-index:20}' +
      '[data-theme="bright"] .top-bd-toggle{background:rgba(255,255,255,0.98)!important;border-color:rgba(217,119,6,0.52)!important;box-shadow:0 4px 12px rgba(15,23,42,0.12)}' +
      '.top-bd-toggle .bd-btn{border:none!important;background:transparent!important;color:#e2e8f0!important;font-family:"Noto Sans Telugu","Plus Jakarta Sans",system-ui,sans-serif!important;font-size:12px!important;font-weight:700!important;padding:5px 12px!important;border-radius:999px!important;cursor:pointer;display:inline-flex!important;align-items:center;gap:5px;white-space:nowrap;transition:all .16s ease;opacity:1!important;visibility:visible!important;line-height:1.25!important;box-shadow:none!important}' +
      '[data-theme="bright"] .top-bd-toggle .bd-btn{color:#334155!important}' +
      '.top-bd-toggle .bd-btn.active[data-bd-theme="bright"]{background:linear-gradient(135deg,#fde047,#f59e0b)!important;color:#09090b!important;box-shadow:0 2px 8px rgba(245,158,11,0.4)!important}' +
      '.top-bd-toggle .bd-btn.active[data-bd-theme="dark"]{background:linear-gradient(135deg,#3b82f6,#1d4ed8)!important;color:#ffffff!important;box-shadow:0 2px 8px rgba(59,130,246,0.45)!important}' +

      /* Bright Theme Tokens & Contrast Rules across All Pages */
      '[data-theme="bright"]{--bg:#f8fafc;--bg2:#eef2ff;--panel:rgba(255,255,255,0.97);--card:rgba(255,255,255,0.96);--text:#0f172a;--muted:#475569;--gold:#b45309;--gold2:#d97706;--border:rgba(180,83,9,0.28);--text-main:#0f172a;--text-muted:#475569;--card-bg:rgba(255,255,255,0.96);--card-border:rgba(180,83,9,0.28)}' +
      '[data-theme="bright"] body{background:linear-gradient(160deg,#f8fafc 0%,#eef2ff 52%,#fef9c3 100%)!important;color:#0f172a!important}' +
      '[data-theme="bright"] .home-thraitha-topbar,[data-theme="bright"] .yug-uniform-topbar{background:rgba(255,255,255,0.97)!important;border-color:rgba(217,119,6,0.42)!important;box-shadow:0 10px 28px rgba(15,23,42,0.1)!important}' +
      '[data-theme="bright"] .ht-brand-pill{color:#92400e!important}' +
      '[data-theme="bright"] .yug-extra-btn{background:#f1f5f9!important;color:#0f172a!important;border-color:rgba(180,83,9,0.38)!important}' +
      '[data-theme="bright"] .yug-extra-btn:hover{background:#fef3c7!important;color:#92400e!important}' +
      '[data-theme="bright"] .ht-tab-bar,[data-theme="bright"] .ht-quick-bar{background:rgba(15,23,42,0.04)!important;border-color:rgba(15,23,42,0.1)!important}' +
      '[data-theme="bright"] .home-thraitha-topbar .ht-tab-btn,[data-theme="bright"] .yug-uniform-topbar .ht-tab-btn,[data-theme="bright"] header.topbar .ht-tab-btn{color:#0f172a!important;background:#eef2ff!important;border-color:#cbd5e1!important}' +
      '[data-theme="bright"] .ht-tab-btn:hover,[data-theme="bright"] .ht-tab-btn.ht-tab-highlight,[data-theme="bright"] .ht-tab-btn.active,[data-theme="bright"] .ht-tab-btn.is-current{background:linear-gradient(135deg,#f5c542,#d97706)!important;color:#09090b!important;border-color:#b45309!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-kala,[data-theme="bright"] #qcBtnKala{background:#e0f2fe!important;color:#0369a1!important;border-color:#0284c7!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-karma,[data-theme="bright"] #qcBtnKarma{background:#fef3c7!important;color:#92400e!important;border-color:#d97706!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-guna,[data-theme="bright"] #qcBtnGuna{background:#dcfce7!important;color:#15803d!important;border-color:#16a34a!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-dwadasa{background:#f3e8ff!important;color:#6b21a8!important;border-color:#9333ea!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-lagnalu{background:#e0e7ff!important;color:#3730a3!important;border-color:#4f46e5!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-nakshatralu{background:#fce7f3!important;color:#9d174d!important;border-color:#db2777!important}' +
      '[data-theme="bright"] .ht-qc-btn.ht-qc-prasna{background:#ffedd5!important;color:#9a3412!important;border-color:#ea580c!important}' +
      '[data-theme="bright"] .ht-qc-btn:hover,[data-theme="bright"] .ht-qc-btn.active,[data-theme="bright"] .ht-qc-btn.is-current{background:linear-gradient(135deg,#f5c542,#d97706)!important;color:#09090b!important;border-color:#b45309!important}' +
      '[data-theme="bright"] .dg-varga-box.guru{background:#dcfce7!important;border-color:#16a34a!important;color:#064e3b!important}' +
      '[data-theme="bright"] .dg-varga-box.guru h3{color:#047857!important}' +
      '[data-theme="bright"] .dg-varga-box.shani{background:#fee2e2!important;border-color:#dc2626!important;color:#7f1d1d!important}' +
      '[data-theme="bright"] .dg-varga-box.shani h3{color:#b91c1c!important}' +
      '[data-theme="bright"] .dg-mini-chip{background:#ffffff!important;color:#0f172a!important;border-color:rgba(15,23,42,0.18)!important}' +
      '[data-theme="bright"] .dg-enemy-pair{background:#fef3c7!important;color:#92400e!important;border-color:#d97706!important}' +
      '[data-theme="bright"] .dg-planet-card{background:#ffffff!important;color:#0f172a!important;border-color:rgba(180,83,9,0.28)!important}' +
      '[data-theme="bright"] .dg-varga-badge.guru{background:#dcfce7!important;color:#15803d!important;border-color:#16a34a!important}' +
      '[data-theme="bright"] .dg-varga-badge.shani{background:#fee2e2!important;color:#b91c1c!important;border-color:#dc2626!important}' +
      '[data-theme="bright"] .dg-house-pill{background:#e0f2fe!important;color:#0369a1!important;border-color:#0284c7!important}' +
      '[data-theme="bright"] .dg-enemy-pill{background:#fef3c7!important;color:#92400e!important;border-color:#d97706!important}' +
      '[data-theme="bright"] .dg-attr-lbl{color:#475569!important}' +
      '[data-theme="bright"] .dg-diseases-box{background:#fef2f2!important;border-color:#f87171!important}' +
      '[data-theme="bright"] .dg-diseases-box .dg-attr-lbl{color:#991b1b!important}' +
      '[data-theme="bright"] .dg-disease-tag{background:#fee2e2!important;color:#991b1b!important;border-color:#ef4444!important}' +
      '[data-theme="bright"] details.dg-rulership{background:#f8fafc!important;border-color:#cbd5e1!important}' +
      '[data-theme="bright"] details.dg-rulership summary{color:#92400e!important}' +
      '[data-theme="bright"] details.dg-rulership p{color:#334155!important}' +
      '[data-theme="bright"] .dg-table th:first-child,[data-theme="bright"] .dg-table td:first-child{background:#f1f5f9!important;color:#0f172a!important}' +
      '[data-theme="bright"] .pj-lesson-body,[data-theme="bright"] .pj-qna-answer,[data-theme="bright"] .ref-details-body{background:#f8fafc!important;color:#1e293b!important;border-color:#cbd5e1!important}' +
      '[data-theme="bright"] .ref-badge.guru{background:#dcfce7!important;color:#15803d!important}' +
      '[data-theme="bright"] .ref-badge.shani{background:#fee2e2!important;color:#b91c1c!important}' +
      '[data-theme="bright"] .ref-badge.deg{background:#fef3c7!important;color:#92400e!important}' +

      '[data-theme="bright"] .dg-topbar,[data-theme="bright"] .ref-topbar,[data-theme="bright"] header.topbar{background:rgba(255,255,255,0.97)!important;border-bottom-color:rgba(217,119,6,0.38)!important;color:#0f172a!important}' +
      '[data-theme="bright"] .view-scroll{background:linear-gradient(160deg,#f8fafc 0%,#eef2ff 52%,#fef9c3 100%)!important;color:#0f172a!important}' +
      '[data-theme="bright"] .dg-brand-title,[data-theme="bright"] .ref-brand-title,[data-theme="bright"] .brand-title,[data-theme="bright"] .ref-hero h1,[data-theme="bright"] .dg-hero h1{color:#92400e!important}' +
      '[data-theme="bright"] .dg-brand-sub,[data-theme="bright"] .ref-brand-sub,[data-theme="bright"] .brand-sub,[data-theme="bright"] .ref-hero p,[data-theme="bright"] .dg-hero p{color:#475569!important}' +
      '[data-theme="bright"] .dg-btn-link,[data-theme="bright"] .ref-btn-link,[data-theme="bright"] header.topbar .btn-icon{background:rgba(245,158,11,0.12)!important;color:#92400e!important;border-color:rgba(217,119,6,0.45)!important}' +
      '[data-theme="bright"] header.topbar .pill{background:#ffffff!important;color:#0f172a!important}' +
      '[data-theme="bright"] .dg-hero,[data-theme="bright"] .ref-hero,[data-theme="bright"] .ref-controls,[data-theme="bright"] .ref-card,[data-theme="bright"] .dg-card,[data-theme="bright"] .dg-controls,[data-theme="bright"] .panel,[data-theme="bright"] .card,[data-theme="bright"] .page-card{background:rgba(255,255,255,0.96)!important;color:#0f172a!important;border-color:rgba(180,83,9,0.28)!important;box-shadow:0 8px 24px rgba(15,23,42,0.08)!important}' +
      '[data-theme="bright"] .ref-pill-btn,[data-theme="bright"] .dg-filter-btn,[data-theme="bright"] .dg-pill-btn{background:#f1f5f9!important;color:#1e293b!important;border-color:rgba(15,23,42,0.18)!important}' +
      '[data-theme="bright"] .ref-pill-btn.active,[data-theme="bright"] .dg-filter-btn.active,[data-theme="bright"] .dg-pill-btn.active{background:linear-gradient(135deg,#fde047,#f59e0b)!important;color:#09090b!important;border-color:#d97706!important}' +
      '[data-theme="bright"] .dg-attr{background:#f8fafc!important;border-color:#e2e8f0!important}' +
      '[data-theme="bright"] .dg-attr-val{color:#0f172a!important}' +
      '[data-theme="bright"] .ref-search,[data-theme="bright"] .dg-search{background:#ffffff!important;color:#0f172a!important;border-color:rgba(217,119,6,0.45)!important}' +
      '[data-theme="bright"] .ref-varga-box.guru{background:rgba(220,252,231,0.85)!important;color:#064e3b!important}' +
      '[data-theme="bright"] .ref-varga-box.guru h3{color:#047857!important}' +
      '[data-theme="bright"] .ref-varga-box.shani{background:rgba(254,226,226,0.85)!important;color:#7f1d1d!important}' +
      '[data-theme="bright"] .ref-varga-box.shani h3{color:#b91c1c!important}' +
      '[data-theme="bright"] .ref-mini-chip{background:rgba(255,255,255,0.92)!important;color:#0f172a!important;border-color:rgba(15,23,42,0.15)!important}' +

      '.theme-switcher{display:none!important}' +
      '@media (max-width:980px){.ht-top-bd-row{grid-template-columns:1fr;justify-items:center;gap:6px}.yug-row0-left,.yug-row0-right{justify-self:center;justify-content:center}.ht-center-logo{height:24px}.ht-center-title{font-size:1.05rem;white-space:normal}}' +
      '@media (max-width:768px){.home-thraitha-topbar,.yug-uniform-topbar{padding:8px 8px;margin:8px auto 12px auto;border-radius:14px}.ht-tab-bar{gap:4px;padding:4px}.ht-tab-btn{padding:5px 8px;font-size:10.5px;border-radius:7px}.ht-quick-bar{gap:5px;margin-top:6px}.ht-live-btn,.ht-qc-btn{padding:4.5px 8px;font-size:10.5px;border-radius:7px}.yug-home-pill,.yug-extra-btn{padding:4px 9px;font-size:11px}}' +
      '@media print{.home-thraitha-topbar,.yug-uniform-topbar,.global-top-bd-strip{display:none!important}}';
    var stHost = document.head || document.documentElement;
    if (stHost) stHost.appendChild(st);
  }

  function updateToggleUI(mode) {
    var btns = document.querySelectorAll('[data-bd-theme]');
    for (var i = 0; i < btns.length; i++) {
      var b = btns[i];
      var isAct = b.getAttribute('data-bd-theme') === mode;
      b.classList.toggle('active', isAct);
      b.setAttribute('aria-pressed', isAct ? 'true' : 'false');
    }
  }

  window.setTheme = function (themeName) {
    var mode = normalizeTheme(themeName);
    document.documentElement.setAttribute('data-theme', mode);
    if (document.body) {
      document.body.setAttribute('data-theme', mode);
    }
    try {
      localStorage.setItem('preferred-theme', mode);
    } catch (e) {}
    updateToggleUI(mode);
  };

  window.toggleThemeMenu = function () {};

  if (!window.__bdDelegatedBound) {
    window.__bdDelegatedBound = true;
    document.addEventListener('click', function (e) {
      var btn = e.target && e.target.closest ? e.target.closest('[data-bd-theme]') : null;
      if (btn) {
        e.preventDefault();
        window.setTheme(btn.getAttribute('data-bd-theme'));
      }
    });
  }

  function markCurrentNav(root) {
    if (!root) return;
    var path = (window.location.pathname || '/').toLowerCase();
    var links = root.querySelectorAll('a[href]');
    for (var i = 0; i < links.length; i++) {
      var href = links[i].getAttribute('href') || '';
      if (!href || href === '/') continue;
      var matched =
        (path === href) ||
        (href === '/rashulu' && path.indexOf('/rashi') === 0) ||
        (href === '/nakshatrams' && path.indexOf('/nakshatram') === 0);
      links[i].classList.toggle('is-current', matched);
    }
  }

  function mountUniformTopbar() {
    injectToggleCoreCSS();

    var homeBar = document.getElementById('homeThraithaTopbar');
    var chakraBar = document.querySelector('header.topbar');
    if (homeBar) {
      markCurrentNav(homeBar);
      updateToggleUI(normalizeTheme(document.documentElement.getAttribute('data-theme')));
      return;
    }
    if (chakraBar) {
      markCurrentNav(chakraBar);
      updateToggleUI(normalizeTheme(document.documentElement.getAttribute('data-theme')));
      if (typeof window.syncTopbarHeight === 'function') window.syncTopbarHeight();
      return;
    }
    if (document.getElementById('yugUniformTopbar')) {
      markCurrentNav(document.getElementById('yugUniformTopbar'));
      updateToggleUI(normalizeTheme(document.documentElement.getAttribute('data-theme')));
      return;
    }

    // Remove legacy injected strips or redundant top-bd-toggles inside .top-control-bar
    var legacyStrip = document.querySelectorAll('.global-top-bd-strip');
    for (var k = 0; k < legacyStrip.length; k++) {
      if (legacyStrip[k].parentNode) legacyStrip[k].parentNode.removeChild(legacyStrip[k]);
    }
    var innerToggles = document.querySelectorAll('.top-control-bar .top-bd-toggle, .top-control-bar-wrapper > .top-bd-toggle');
    for (var t = 0; t < innerToggles.length; t++) {
      if (innerToggles[t].parentNode) innerToggles[t].parentNode.removeChild(innerToggles[t]);
    }

    // Collect page-specific extra controls declared with data-yug-page-extra
    var extrasNodes = Array.prototype.slice.call(document.querySelectorAll('[data-yug-page-extra]'));
    // If a .top-control-bar only contains .language-switcher (no chart/karma/aspect tools), hoist its language-switcher to #yugPageExtras too
    var legacyBars = document.querySelectorAll('.top-control-bar');
    for (var lb = 0; lb < legacyBars.length; lb++) {
      var barEl = legacyBars[lb];
      if (!barEl.querySelector('#karmaBtn, #chupuluBtn, #vivaranaToggleBtn, #topNakshatraBtn, .top-btn-nakshatra, .top-btn-karma')) {
        var langEl = barEl.querySelector('.language-switcher');
        if (langEl && extrasNodes.indexOf(langEl) === -1) {
          langEl.setAttribute('data-yug-page-extra', '1');
          extrasNodes.push(langEl);
          barEl.classList.add('yug-extras-source');
        }
      }
    }

    var nav = document.createElement('nav');
    nav.id = 'yugUniformTopbar';
    nav.className = 'home-thraitha-topbar yug-uniform-topbar print-hide';
    nav.setAttribute('aria-label', 'త్రైత సిద్ధాంతం ప్రధాన నావిగేషన్');
    nav.innerHTML =
      '<div class="ht-top-bd-row">' +
        '<div class="yug-row0-left">' +
          '<a href="/" class="yug-home-pill">🏠 హోమ్</a>' +
          '<span id="yugPageExtras" class="yug-page-extras"></span>' +
        '</div>' +
        '<div class="ht-center-brand">' +
          '<span class="ht-logo-badge"><img src="/static/images/brand_logo.png" alt="Logo" class="ht-center-logo"></span>' +
          '<span class="ht-center-title">త్రైత సిద్ధాంత జ్యోతిష్యం</span>' +
          '<span class="ht-logo-badge"><img src="/static/images/brand_logo.png" alt="Logo" class="ht-center-logo"></span>' +
        '</div>' +
        '<div class="yug-row0-right">' +
          '<div class="top-bd-toggle" role="group" aria-label="Theme Mode">' +
            '<button type="button" class="bd-btn" data-bd-theme="bright" onclick="setTheme(\'bright\')">☀ Bright</button>' +
            '<button type="button" class="bd-btn" data-bd-theme="dark" onclick="setTheme(\'dark\')">🌙 Dark</button>' +
          '</div>' +
        '</div>' +
      '</div>' +
      '<div class="ht-tab-bar">' +
        '<a href="/thraitha_3d_chakras?tab=dob" class="ht-tab-btn">📋 జాఫతకము (DOB)</a>' +
        '<a href="/thraitha_3d_chakras?tab=mudra" class="ht-tab-btn">🔱 దేవుని ముద్ర &amp; చిహ్నం</a>' +
        '<a href="/thraitha_3d_chakras?tab=planner" class="ht-tab-btn">🕒 టైమ్‌టేబుల్ &amp; స్కానర్</a>' +
        '<a href="/thraitha_3d_chakras?tab=lab" class="ht-tab-btn">🧠 కర్మ ప్రయోగశాల</a>' +
        '<a href="/thraitha_3d_chakras?tab=match" class="ht-tab-btn">🤝 పొంతన</a>' +
      '</div>' +
      '<div class="ht-quick-bar">' +
        '<a href="/thraitha_3d_chakras?tab=live" class="ht-live-btn" title="కాలాన్ని నేనే (పరమాత్మ) — ప్రస్తుత రియల్-టైమ్ లైవ్ గోచారం &amp; 3D చక్రాలు"><span class="ht-live-dot"></span><span>LIVE</span></a>' +
        '<a href="/thraitha_3d_chakras?tab=kala" class="ht-qc-btn ht-qc-kala">☀ కాలచక్రం</a>' +
        '<a href="/thraitha_3d_chakras?tab=karma" class="ht-qc-btn ht-qc-karma">☸ కర్మచక్రం</a>' +
        '<a href="/thraitha_3d_chakras?tab=guna" class="ht-qc-btn ht-qc-guna">◎ గుణచక్రం</a>' +
        '<a href="/dwadasa_grahamulu" class="ht-qc-btn ht-qc-dwadasa" title="ద్వాదశ గ్రహముల సంపూర్ణ లక్షణాలు, వర్గ విభజన &amp; ఫలితాలు">🪐 ద్వాదశ గ్రహములు</a>' +
        '<a href="/rashulu" class="ht-qc-btn ht-qc-lagnalu" title="12 లగ్నాలు — లగ్నాధిపతులు, వర్గ విభజన &amp; 9 పాదాలు">🧭 12 లగ్నాలు</a>' +
        '<a href="/nakshatrams" class="ht-qc-btn ht-qc-nakshatralu" title="27 నక్షత్రాలు — అధిపతులు, నామాక్షరాలు &amp; 108 పాదాలు">★ 27 నక్షత్రాలు</a>' +
        '<a href="/prasna_javabu" class="ht-qc-btn ht-qc-prasna" title="జ్యోతిష్యములో 34 ప్రశ్నలు - జవాబులు &amp; ప్రాథమిక పాఠాలు">❓ ప్రశ్న - జవాబు</a>' +
      '</div>';

    if (document.body) {
      var bodyStyle = window.getComputedStyle(document.body);
      if (bodyStyle && bodyStyle.display === 'flex' && bodyStyle.flexDirection === 'row') {
        document.body.style.flexDirection = 'column';
        if (bodyStyle.justifyContent === 'center') {
          document.body.style.justifyContent = 'flex-start';
        }
        document.body.style.alignItems = 'center';
      }
      document.body.insertBefore(nav, document.body.firstChild);

      var extrasHost = document.getElementById('yugPageExtras');
      for (var j = 0; j < extrasNodes.length; j++) {
        var el = extrasNodes[j];
        var srcContainer = el.closest('.yug-extras-source, .top-control-bar-wrapper');
        el.style.display = '';
        if (el.tagName === 'BUTTON' || el.tagName === 'A') {
          if (!el.classList.contains('yug-extra-btn') && !el.classList.contains('cal-cover-btn')) {
            el.classList.add('yug-extra-btn');
          }
        }
        extrasHost.appendChild(el);
        if (srcContainer && srcContainer.parentNode && !srcContainer.querySelector('[data-yug-page-extra]')) {
          srcContainer.parentNode.removeChild(srcContainer);
        }
      }
    }

    markCurrentNav(nav);
    updateToggleUI(normalizeTheme(document.documentElement.getAttribute('data-theme')));
  }

  function ensureLanguageFontsAsync() {
    if (!document.head || document.getElementById('yugAsyncLangFonts')) return;
    if (document.querySelector('link[href*="fonts.googleapis.com/css"]')) return;
    var lang = (document.documentElement.getAttribute('lang') || 'te').toLowerCase().slice(0, 2);
    var extraMap = {
      hi: 'family=Noto+Sans+Devanagari:wght@400;600;700&',
      kn: 'family=Noto+Sans+Kannada:wght@400;600;700&',
      ta: 'family=Noto+Sans+Tamil:wght@400;600;700&',
      ml: 'family=Noto+Sans+Malayalam:wght@400;600;700&',
      or: 'family=Noto+Sans+Oriya:wght@400;600;700&'
    };
    var fam = (extraMap[lang] || '') + 'family=Noto+Sans+Telugu:wght@400;600;700;800&family=Plus+Jakarta+Sans:wght@500;600;700;800';
    var l = document.createElement('link');
    l.id = 'yugAsyncLangFonts';
    l.rel = 'stylesheet';
    l.href = 'https://fonts.googleapis.com/css2?' + fam + '&display=swap';
    document.head.appendChild(l);
  }

  var initial = 'dark';
  try {
    initial = normalizeTheme(localStorage.getItem('preferred-theme'));
  } catch (e) {}
  document.documentElement.setAttribute('data-theme', initial);
  injectToggleCoreCSS();

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', function () {
      window.setTheme(initial);
      mountUniformTopbar();
      ensureLanguageFontsAsync();
    });
  } else {
    window.setTheme(initial);
    mountUniformTopbar();
    ensureLanguageFontsAsync();
  }
})();
