/* Orin sourcing workspace — small, framework-free interaction layer. */
(function () {
  "use strict";

  const $ = (selector, root = document) => root.querySelector(selector);
  const $$ = (selector, root = document) => Array.from(root.querySelectorAll(selector));

  function csrfToken() {
    const match = document.cookie.match(/(?:^|; )csrftoken=([^;]+)/);
    return match ? decodeURIComponent(match[1]) : "";
  }

  async function api(url, options = {}) {
    const res = await fetch(url, {
      method: options.method || "POST",
      headers: {
        "Content-Type": "application/json",
        "X-CSRFToken": csrfToken(),
      },
      body: options.body === undefined ? undefined : JSON.stringify(options.body),
    });
    let data = {};
    try { data = await res.json(); } catch (_) { /* empty body */ }
    if (!res.ok) throw new Error(data.error || "Request failed (" + res.status + ")");
    return data;
  }

  let toastTimer = null;
  function toast(message, kind) {
    const el = $("#toast");
    if (!el) return;
    el.textContent = message;
    el.className = "toast is-visible " + (kind === "bad" ? "is-bad" : "is-ok");
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.className = "toast"; }, 3600);
  }

  function openModal(id) {
    const modal = document.getElementById(id);
    if (!modal) return;
    modal.hidden = false;
    document.body.classList.add("modal-open");
    const first = modal.querySelector("textarea, input, select, button");
    if (first) setTimeout(() => first.focus(), 30);
  }

  function closeModal(modal) {
    if (typeof modal === "string") modal = document.getElementById(modal);
    if (!modal) return;
    modal.hidden = true;
    if (!$$(".modal:not([hidden])").length) document.body.classList.remove("modal-open");
  }

  window.Orin = { api, toast, openModal, closeModal };

  // --- generic modal behaviour -------------------------------------------
  document.addEventListener("click", (event) => {
    const opener = event.target.closest("[data-open-modal]");
    if (opener) {
      event.preventDefault();
      openModal(opener.dataset.openModal);
      return;
    }
    if (event.target.closest("[data-close-modal]")) {
      const modal = event.target.closest(".modal");
      if (modal) closeModal(modal);
    }
  });

  document.addEventListener("keydown", (event) => {
    if (event.key !== "Escape") return;
    const open = $$(".modal:not([hidden])").pop();
    if (open) closeModal(open);
  });

  function showError(selector, message) {
    const el = $(selector);
    if (!el) return;
    el.textContent = message;
    el.hidden = !message;
  }

  function busy(button, label) {
    if (!button) return () => {};
    const original = button.textContent;
    button.disabled = true;
    button.textContent = label;
    return () => { button.disabled = false; button.textContent = original; };
  }

  const reduceMotion = () =>
    window.matchMedia("(prefers-reduced-motion: reduce)").matches;

  function tweenNumber(el, from, to) {
    if (!el) return;
    if (el._tween) cancelAnimationFrame(el._tween);
    if (reduceMotion()) { el.textContent = to; return; }
    const decimals = (String(to).split(".")[1] || "").length;
    const duration = 620;
    const started = performance.now();
    const step = (now) => {
      const t = Math.min(1, (now - started) / duration);
      const eased = 1 - Math.pow(1 - t, 3);
      const value = from + (to - from) * eased;
      el.textContent = decimals ? value.toFixed(decimals) : Math.round(value);
      el._tween = t < 1 ? requestAnimationFrame(step) : null;
    };
    el._tween = requestAnimationFrame(step);
  }

  function updateStats(stats) {
    if (!stats) return;
    Object.keys(stats).forEach((key) => {
      const el = document.querySelector('[data-stat="' + key + '"]');
      if (!el) return;
      const from = parseFloat(el.textContent) || 0;
      const to = Number(stats[key]) || 0;
      if (from === to) return;
      tweenNumber(el, from, to);
      el.classList.remove("is-changed");
      void el.offsetWidth;
      el.classList.add("is-changed");
      setTimeout(() => el.classList.remove("is-changed"), 760);
    });
  }

  function reasonChip(kind, text) {
    const span = document.createElement("span");
    span.className = "reason " + kind;
    span.textContent = text;
    return span;
  }

  function updateRowFromRanking(el, item) {
    const verdict = String(item.verdict || "").toLowerCase();

    const rank = el.querySelector(".rank-num");
    if (rank) rank.textContent = item.rank;

    const scoreNum = el.querySelector(".score-num");
    if (scoreNum) {
      scoreNum.className = "score-num verdict-text-" + verdict;
      tweenNumber(scoreNum, parseFloat(scoreNum.textContent) || 0, item.score);
    }

    const bar = el.querySelector(".score-bar i");
    if (bar) {
      bar.className = "verdict-bg-" + verdict;
      bar.style.setProperty("--score", item.score + "%");
    }

    const verdictEl = el.querySelector(".cand-score .verdict");
    if (verdictEl) {
      verdictEl.className = "verdict verdict-" + verdict;
      verdictEl.textContent = item.verdict_label;
    }

    el.classList.toggle("is-shortlisted", item.stage === "SHORTLISTED");

    const titleRow = el.querySelector(".cand-title-row");
    if (titleRow) {
      const pill = titleRow.querySelector(".pill");
      if (item.stage === "SHORTLISTED" && !pill) {
        const created = document.createElement("span");
        created.className = "pill pill-open";
        created.textContent = "Shortlisted";
        titleRow.appendChild(created);
      } else if (item.stage !== "SHORTLISTED" && pill) {
        pill.remove();
      }
    }

    const reasonRow = el.querySelector(".reason-row");
    if (!reasonRow) return;
    reasonRow.textContent = "";
    (item.met || []).forEach((label) => {
      reasonRow.appendChild(reasonChip("ok", "✓ " + label));
    });
    if (item.gap) {
      const isBlocker = item.gap.is_must_have && item.gap.status === "MISS";
      const mark = item.gap.status === "MISS" ? "✗" : "?";
      reasonRow.appendChild(reasonChip(isBlocker ? "bad" : "warn", mark + " " + item.gap.label));
    }
    (item.blockers || []).forEach((label) => {
      reasonRow.appendChild(reasonChip("bad", "Blocked: " + label));
    });
  }

  function applyRanking(result) {
    const list = document.querySelector("[data-cand-list]");
    if (!list || !result || !result.ranking) return;

    const byId = new Map();
    list.querySelectorAll(".cand-row[data-match]").forEach((el) => {
      byId.set(el.dataset.match, el);
    });

    const ordered = [];
    result.ranking.forEach((item) => {
      const el = byId.get(String(item.match_id));
      if (!el) return;
      updateRowFromRanking(el, item);
      ordered.push(el);
    });
    if (!ordered.length) return;

    const first = new Map();
    if (!reduceMotion()) {
      ordered.forEach((el) => first.set(el, el.getBoundingClientRect().top));
    }

    ordered.forEach((el) => list.appendChild(el));

    if (!reduceMotion()) {
      ordered.forEach((el) => {
        const delta = first.get(el) - el.getBoundingClientRect().top;
        if (!delta) return;
        el.animate(
          [{ transform: "translateY(" + delta + "px)" }, { transform: "none" }],
          { duration: 460, easing: "cubic-bezier(.2,.7,.3,1)" }
        );
        el.classList.remove("is-moved");
        void el.offsetWidth;
        el.classList.add("is-moved");
      });
    }

    list.classList.add("is-live");
    updateStats(result.stats);
  }

  // --- new role ------------------------------------------------------------
  const newRoleForm = $("#new-role-form");
  if (newRoleForm) {
    newRoleForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      showError("#new-role-error", "");
      const data = Object.fromEntries(new FormData(newRoleForm).entries());
      const payload = {};
      Object.keys(data).forEach((key) => {
        const value = String(data[key] || "").trim();
        if (value) payload[key] = value;
      });
      const restore = busy($("#create-role"), "Creating…");
      try {
        const created = await api("/api/roles", { body: payload });
        window.location.href = "/roles/" + created.role_id + "/";
      } catch (error) {
        showError("#new-role-error", error.message);
        restore();
      }
    });
  }

  const previewButton = $("#preview-jd");
  if (previewButton) {
    const renderPreview = async () => {
      const raw = ($("#nr-jd") || {}).value || "";
      if (raw.trim().length < 20) return;
      previewButton.disabled = true;
      previewButton.textContent = "Parsing…";
      try {
        const preview = await api("/api/preview-jd", { body: { jd_raw: raw } });
        const box = $("#jd-preview");
        const chips = $("#preview-chips");
        box.hidden = false;
        const summary = $("#preview-summary");
        if (summary) {
          const bits = [];
          if (preview.seniority) bits.push("seniority: " + preview.seniority.toLowerCase());
          if (preview.salary_min) bits.push("band: " + preview.salary_min + "–" + (preview.salary_max || "?") + " " + (preview.currency || ""));
          summary.textContent = bits.join(" · ");
        }
        chips.innerHTML = "";
        (preview.requirements || []).forEach((req) => {
          const chip = document.createElement("span");
          chip.className = "chip req-chip " + (req.is_must_have ? "req-chip-must" : "req-chip-nice");
          chip.textContent = req.label + " · w" + req.weight;
          chip.title = req.evidence || req.kind;
          chips.appendChild(chip);
        });
        if (!(preview.requirements || []).length) {
          chips.innerHTML = '<span class="muted small">Nothing recognised — add requirements manually once the role exists.</span>';
        }
      } catch (error) {
        toast(error.message, "bad");
      } finally {
        previewButton.disabled = false;
        previewButton.textContent = "Parse preview";
      }
    };
    previewButton.addEventListener("click", renderPreview);
    const jd = $("#nr-jd");
    if (jd) jd.addEventListener("blur", renderPreview);
  }

  // --- add candidates (role page or pool page) ------------------------------
  const addForm = $("#add-candidates-form");
  if (addForm) {
    addForm.addEventListener("submit", async (event) => {
      event.preventDefault();
      showError("#add-candidates-error", "");
      const roleId = addForm.dataset.roleId;
      const text = ($("#ac-text") || {}).value || "";
      const source = ($("#ac-source") || {}).value || "Pasted";
      if (text.trim().length < 20) {
        showError("#add-candidates-error", "Paste at least one profile.");
        return;
      }
      const restore = busy($("#add-candidates-submit"), "Adding…");
      try {
        const url = roleId ? "/api/roles/" + roleId + "/candidates" : "/api/candidates";
        const result = await api(url, { body: { text, source } });
        const parts = [result.created + " added"];
        if (result.merged) parts.push(result.merged + " merged as duplicate" + (result.merged === 1 ? "" : "s"));
        toast(parts.join(" · "));
        setTimeout(() => window.location.reload(), 650);
      } catch (error) {
        showError("#add-candidates-error", error.message);
        restore();
      }
    });
  }

  // --- requirement weight / must-have edits (live re-rank, no reload) --------
  document.addEventListener("click", async (event) => {
    const weight = event.target.closest("[data-weight]");
    if (weight) {
      const row = weight.closest(".req-row");
      const badge = row.querySelector(".weight-badge");
      const current = parseInt(badge.textContent, 10) || 3;
      const next = Math.min(5, Math.max(1, current + parseInt(weight.dataset.weight, 10)));
      if (next === current) return;
      badge.textContent = next;
      try {
        const result = await api("/api/requirements/" + row.dataset.req, {
          method: "PATCH",
          body: { weight: next },
        });
        applyRanking(result);
      } catch (error) {
        toast(error.message, "bad");
        badge.textContent = current;
      }
      return;
    }

    const must = event.target.closest("[data-must]");
    if (must) {
      const row = must.closest(".req-row");
      const makeMust = !must.classList.contains("on");
      must.classList.toggle("on", makeMust);
      must.textContent = makeMust ? "must" : "nice";
      try {
        const result = await api("/api/requirements/" + row.dataset.req, {
          method: "PATCH",
          body: { is_must_have: makeMust },
        });
        applyRanking(result);
      } catch (error) {
        toast(error.message, "bad");
        must.classList.toggle("on", !makeMust);
        must.textContent = !makeMust ? "must" : "nice";
      }
    }
  });

  // --- add requirement ------------------------------------------------------
  const addRequirement = $("#add-requirement-form");
  if (addRequirement) {
    addRequirement.addEventListener("submit", async (event) => {
      event.preventDefault();
      const form = new FormData(addRequirement);
      const payload = {
        label: form.get("label"),
        kind: form.get("kind"),
        is_must_have: form.get("is_must_have") === "on",
      };
      try {
        await api("/api/roles/" + addRequirement.dataset.roleId + "/requirements", { body: payload });
        window.location.reload();
      } catch (error) {
        toast(error.message, "bad");
      }
    });
  }

  // --- stage changes (shortlist / dismiss / restore) ------------------------
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("[data-stage]");
    if (!button || !button.dataset.match) return;
    event.preventDefault();
    const restore = busy(button, "…");
    try {
      await api("/api/matches/" + button.dataset.match + "/stage", {
        body: { stage: button.dataset.stage },
      });
      window.location.reload();
    } catch (error) {
      toast(error.message, "bad");
      restore();
    }
  });

  // --- rescore --------------------------------------------------------------
  const rescore = $("#rescore-role");
  if (rescore) {
    rescore.addEventListener("click", async () => {
      const restore = busy(rescore, "Re-scoring…");
      try {
        const result = await api("/api/roles/" + rescore.dataset.roleId + "/rescore", { body: {} });
        toast("Re-scored " + result.scored + " candidates.");
        setTimeout(() => window.location.reload(), 500);
      } catch (error) {
        toast(error.message, "bad");
        restore();
      }
    });
  }

  // --- comparison picker ----------------------------------------------------
  const picks = $$("[data-pick]");
  const compareBar = $("[data-compare-bar]");
  if (picks.length && compareBar) {
    const countEl = compareBar.querySelector("[data-compare-count]");
    const goEl = compareBar.querySelector("[data-compare-go]");
    const limit = 4;
    const refresh = () => {
      const picked = picks.filter((box) => box.checked).map((box) => box.dataset.pick);
      picks.forEach((box) => {
        box.disabled = picked.length >= limit && !box.checked;
        const row = box.closest(".cand-row");
        if (row) row.classList.toggle("is-picked", box.checked);
      });
      if (countEl) countEl.textContent = picked.length;
      if (goEl) {
        goEl.href =
          "/roles/" + compareBar.dataset.roleId + "/compare/?candidates=" + picked.join(",");
        goEl.classList.toggle("is-disabled", picked.length < 2);
      }
      compareBar.classList.toggle("is-visible", picked.length > 0);
    };
    document.addEventListener("change", (event) => {
      if (event.target.matches("[data-pick]")) refresh();
    });
    refresh();
  }

  // --- count-up on load (insights + any [data-count]) -----------------------
  $$("[data-count]").forEach((el) => {
    const target = parseFloat(el.dataset.count);
    if (Number.isNaN(target)) return;
    tweenNumber(el, 0, target);
  });
})();
