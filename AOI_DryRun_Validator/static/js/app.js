(() => {
    let ALL_MODELS = [];
    let FILTERED_MODELS = [];
    let SELECTED_MODELS = new Set();
    let ACTIVE_MODEL = null;
    let EXPLORER_FOLDERS = [];
    let chartFunnel = null;
    let chartVerdict = null;
    let pollTimer = null;
    let lastDiscRunning = false;
    let lastDryRunning = false;

    const esc = (s) => String(s ?? "").replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;");

    function toast(msg, kind = "info") {
        const box = document.getElementById("toast-container");
        const el = document.createElement("div");
        el.className = `toast ${kind}`;
        el.textContent = msg;
        box.appendChild(el);
        setTimeout(() => el.remove(), 4200);
    }

    function verdictBadge(v) {
        const u = String(v || "").toUpperCase();
        if (u === "GOOD TO GO") return `<span class="badge pass">GOOD TO GO</span>`;
        if (u === "PENDING LINE TEST") return `<span class="badge info">PENDING LINE TEST</span>`;
        if (u === "MONITOR") return `<span class="badge warn">MONITOR</span>`;
        return `<span class="badge fail">${esc(u || "NEEDS RETRAIN")}</span>`;
    }

    function gatePairHtml(boards, inspPct, g2, g3) {
        if (!boards) return `<span class="muted">0 boards</span>`;
        const pct = inspPct !== null && inspPct !== undefined ? `${inspPct}%` : "N/A";
        const cls = g3 ? "pass" : "warn";
        return `<span class="badge info">${boards} b</span> <span class="badge ${cls}">${pct}</span>`;
    }

    function switchTab(tabId) {
        document.querySelectorAll(".tab-btn").forEach(b => b.classList.toggle("active", b.dataset.tab === tabId));
        document.querySelectorAll(".tab-panel").forEach(p => p.classList.toggle("active", p.id === `tab-${tabId}`));
        if (tabId === "monitor") {
            pollStatus();
            loadJobHistory();
        } else if (tabId === "explorer") {
            loadSettings();
        }
    }

    async function apiFetch(url, opts = {}) {
        const res = await fetch(url, opts);
        const data = await res.json().catch(() => ({}));
        if (!res.ok && data.status !== "busy") {
            throw new Error(data.error || data.message || `HTTP ${res.status}`);
        }
        return data;
    }

    // -------------------------------------------------------------------------
    // OVERVIEW
    // -------------------------------------------------------------------------
    async function loadOverview() {
        try {
            const data = await apiFetch("/api/overview");
            const k = data.kpis;
            const meta = data.meta;
            document.getElementById("overview-meta-text").textContent =
                `Excel: ${meta.excel_path} (${meta.row_count.toLocaleString()} rows) | Loaded: ${meta.loaded_at || "-"} | Weights: ${meta.weights_count.toLocaleString()} .pt files`;

            document.getElementById("kpi-g2-passed").textContent = `${k.learned_gate2_passed.toLocaleString()} / ${k.learned_models.toLocaleString()}`;
            document.getElementById("kpi-g2-passed-sub").textContent = `${k.learned_gate2_passed_pct}% of learned • Live: ${k.learned_live_g2} • Dry-Run: ${k.learned_dry_g2}`;
            document.getElementById("kpi-g2-pending").textContent = `${k.learned_gate2_pending.toLocaleString()} / ${k.learned_models.toLocaleString()}`;
            document.getElementById("kpi-g2-pending-sub").textContent = `${k.learned_gate2_pending_pct}% remaining • In AOI Excel: ${k.pending_in_excel} • Outside Excel: ${k.pending_outside_excel}`;
            document.getElementById("kpi-dry-boards").textContent = k.all_dry_boards_total.toLocaleString();
            document.getElementById("kpi-dry-models").textContent = `${k.learned_dry_g2} learned models tested • ${k.all_dry_images_total.toLocaleString()} E-images`;
            document.getElementById("kpi-discovered-folders").textContent = k.discovered_folders_total.toLocaleString();
            document.getElementById("kpi-discovered-models").textContent = `${k.learned_discovered_models} / ${k.learned_models} learned models matched`;
            document.getElementById("kpi-learned-models").textContent = k.learned_models.toLocaleString();
            document.getElementById("kpi-learned-sub").textContent = `In AOI Excel: ${k.learned_in_excel} / ${k.total_models} • Other lines/older: ${k.learned_outside_excel}`;

            // Populate machine filter dropdown
            const selMach = document.getElementById("flt-machine");
            const prevVal = selMach.value;
            selMach.innerHTML = `<option value="ALL">All Machines</option>` +
                (meta.machines || []).map(m => `<option value="${esc(m)}">${esc(m)}</option>`).join("");
            if ([...selMach.options].some(o => o.value === prevVal)) selMach.value = prevVal;

            // Machine breakdown table (Gate 2 focused)
            const tb = document.getElementById("tbody-machine-breakdown");
            tb.innerHTML = (data.machine_breakdown || []).map(m => {
                const pctCls = m.gate2_pct >= 80 ? "pass" : (m.gate2_pct >= 50 ? "warn" : "fail");
                return `
                <tr>
                    <td><strong>${esc(m.machine)}</strong></td>
                    <td>${esc(m.bay)}</td>
                    <td><code>${esc(m.archive_root)}</code></td>
                    <td>${m.total_models}</td>
                    <td>${m.trained_models}</td>
                    <td><span class="badge pass">${m.gate2_passed}</span></td>
                    <td><span class="badge ${m.gate2_pending > 0 ? "warn" : "pass"}">${m.gate2_pending}</span></td>
                    <td><span class="badge ${pctCls}">${m.gate2_pct}%</span></td>
                    <td>${m.pending_with_folders}</td>
                    <td>${m.dry_g2_models}</td>
                </tr>`;
            }).join("");

            renderOverviewCharts(k, data.gate2_breakdown || {}, data.machine_breakdown || []);
        } catch (e) {
            toast(`Overview error: ${e.message}`, "err");
        }
    }

    function renderOverviewCharts(k, g2b, machineBreakdown) {
        const isDark = document.documentElement.getAttribute("data-theme") !== "light";
        const textColor = isDark ? "#94a3b8" : "#475569";
        const gridColor = isDark ? "rgba(148,163,184,0.12)" : "rgba(15,23,42,0.08)";

        if (chartFunnel) chartFunnel.destroy();
        const machLabels = (machineBreakdown || []).map(m => `${m.machine} (${m.bay})`);
        chartFunnel = new Chart(document.getElementById("chart-gate-funnel").getContext("2d"), {
            type: "bar",
            data: {
                labels: machLabels,
                datasets: [
                    { label: "Learned (.pt)", data: (machineBreakdown || []).map(m => m.trained_models), backgroundColor: "rgba(59,130,246,0.75)" },
                    { label: "Gate 2 Passed", data: (machineBreakdown || []).map(m => m.gate2_passed), backgroundColor: "rgba(16,185,129,0.85)" },
                    { label: "Pending Gate 2", data: (machineBreakdown || []).map(m => m.gate2_pending), backgroundColor: "rgba(245,158,11,0.85)" }
                ]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                scales: {
                    x: { ticks: { color: textColor }, grid: { display: false } },
                    y: { ticks: { color: textColor }, grid: { color: gridColor }, beginAtZero: true }
                },
                plugins: { legend: { labels: { color: textColor } } }
            }
        });

        const vLabels = [
            "Passed (Live Only)",
            "Passed (Live + Dry-Run)",
            "Passed (Dry-Run Only)",
            "Pending (In AOI Excel)",
            "Pending (Outside Excel)"
        ];
        const vCounts = [
            g2b.passed_live_only || 0,
            g2b.passed_both || 0,
            g2b.passed_dry_only || 0,
            g2b.pending_in_excel || 0,
            g2b.pending_outside_excel || 0
        ];
        if (chartVerdict) chartVerdict.destroy();
        chartVerdict = new Chart(document.getElementById("chart-verdict-donut").getContext("2d"), {
            type: "doughnut",
            data: {
                labels: vLabels,
                datasets: [{
                    data: vCounts,
                    backgroundColor: ["#10b981", "#06b6d4", "#3b82f6", "#f59e0b", "#64748b"],
                    borderWidth: 2,
                    borderColor: isDark ? "#111827" : "#ffffff"
                }]
            },
            options: {
                responsive: true,
                maintainAspectRatio: false,
                cutout: "60%",
                plugins: { legend: { position: "right", labels: { color: textColor } } }
            }
        });
    }

    // -------------------------------------------------------------------------
    // MODELS TABLE & FILTERS
    // -------------------------------------------------------------------------
    async function loadModels() {
        try {
            const data = await apiFetch("/api/models");
            ALL_MODELS = data.models || [];
            applyModelFilters();
        } catch (e) {
            toast(`Failed loading models: ${e.message}`, "err");
        }
    }

    function applyModelFilters() {
        const q = (document.getElementById("flt-search").value || "").trim().toLowerCase();
        const mach = document.getElementById("flt-machine").value;
        const tr = document.getElementById("flt-trained").value;
        const disc = document.getElementById("flt-discovered").value;
        const dry = document.getElementById("flt-dry-tested").value;
        const verd = document.getElementById("flt-verdict").value;
        const fb = document.getElementById("flt-fb").value;

        FILTERED_MODELS = ALL_MODELS.filter(m => {
            if (q && !m.model.toLowerCase().includes(q) && !m.machines.some(x => x.toLowerCase().includes(q))) return false;
            if (mach !== "ALL" && !m.machines.includes(mach)) return false;
            if (tr === "yes" && !m.has_weights) return false;
            if (tr === "no" && m.has_weights) return false;
            if (disc === "yes" && m.discovered_folders === 0) return false;
            if (disc === "no" && m.discovered_folders > 0) return false;
            if (dry === "yes" && m.dry_boards === 0) return false;
            if (dry === "no" && m.dry_boards > 0) return false;
            if (verd !== "ALL" && m.comb_verdict !== verd) return false;
            if (fb !== "all") {
                if (fb === "unreviewed" && m.fb_status) return false;
                if (fb !== "unreviewed" && (m.fb_status || "").toLowerCase() !== fb) return false;
            }
            return true;
        });

        document.getElementById("models-count-label").textContent = `${FILTERED_MODELS.length} / ${ALL_MODELS.length} models`;
        const tb = document.getElementById("tbody-models");
        const slice = FILTERED_MODELS.slice(0, 400);
        tb.innerHTML = slice.map(m => {
            const checked = SELECTED_MODELS.has(m.model) ? "checked" : "";
            const g1 = m.has_weights
                ? `<span class="badge pass">${m.best_top1_pct !== null ? m.best_top1_pct + "%" : ".pt"}</span>`
                : `<span class="badge fail">No .pt</span>`;
            const foldersBadge = m.discovered_folders > 0
                ? `<span class="badge info">${m.discovered_folders} (${m.discovered_with_imgs} E)</span>`
                : `<span class="muted">0</span>`;
            const fbBadge = m.fb_status ? `<span class="badge purple">${esc(m.fb_status)}</span>` : `<span class="muted">-</span>`;
            return `
                <tr>
                    <td><input type="checkbox" class="row-chk" data-model="${esc(m.model)}" ${checked}></td>
                    <td><strong>${esc(m.model)}</strong></td>
                    <td>${esc(m.machines.join(", "))} <span class="muted">(${esc(m.bays.join(","))})</span></td>
                    <td>${esc(m.min_date)} &rarr; ${esc(m.max_date)}</td>
                    <td>${m.hist_total_boards.toLocaleString()}</td>
                    <td>${g1}</td>
                    <td>${foldersBadge}</td>
                    <td>${gatePairHtml(m.live_boards, m.live_insp_pct, m.live_gate2, m.live_gate3)}</td>
                    <td>${gatePairHtml(m.dry_boards, m.dry_insp_pct, m.dry_gate2, m.dry_gate3)}</td>
                    <td>${verdictBadge(m.comb_verdict)}</td>
                    <td>${fbBadge}</td>
                    <td><button class="btn btn-secondary btn-sm btn-inspect" data-model="${esc(m.model)}">Inspect</button></td>
                </tr>`;
        }).join("");

        tb.querySelectorAll(".row-chk").forEach(chk => {
            chk.addEventListener("change", () => {
                if (chk.checked) SELECTED_MODELS.add(chk.dataset.model);
                else SELECTED_MODELS.delete(chk.dataset.model);
                updateSelectedLabel();
            });
        });
        tb.querySelectorAll(".btn-inspect").forEach(btn => {
            btn.addEventListener("click", () => openModelDrilldown(btn.dataset.model));
        });
        updateSelectedLabel();
    }

    function updateSelectedLabel() {
        document.getElementById("selected-count-label").textContent = `${SELECTED_MODELS.size} selected`;
    }

    // -------------------------------------------------------------------------
    // DISCOVERY & DRY-RUN TRIGGERS
    // -------------------------------------------------------------------------
    async function triggerDiscovery(modelsArr) {
        const use_tier1 = document.getElementById("cfg-tier1").checked;
        const use_tier2 = document.getElementById("cfg-tier2").checked;
        const max_per_model = Math.max(5, Number(document.getElementById("cfg-max-boards").value || 5) * 4);
        const mach = document.getElementById("flt-machine").value;
        try {
            const payload = {
                models: modelsArr,
                machines: mach !== "ALL" ? [mach] : null,
                use_tier1,
                use_tier2,
                max_per_model
            };
            const res = await apiFetch("/api/discover", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            toast(res.message || "Discovery started", "ok");
            document.getElementById("discover-banner").classList.remove("hidden");
            pollStatus();
        } catch (e) {
            toast(`Discovery error: ${e.message}`, "err");
        }
    }

    async function triggerDryRun(modelsArr, customFolders = null) {
        const max_boards_per_model = Number(document.getElementById("cfg-max-boards").value || 5);
        const confidence_threshold = Number(document.getElementById("cfg-conf-th").value || 0.98);
        const skip_already_tested = document.getElementById("cfg-skip-tested").checked;
        try {
            const res = await apiFetch("/api/dryrun/start", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify({
                    models: modelsArr,
                    custom_folders: customFolders,
                    max_boards_per_model,
                    confidence_threshold,
                    skip_already_tested
                })
            });
            toast(res.message || "Dry-run started!", "ok");
            switchTab("monitor");
            pollStatus();
        } catch (e) {
            toast(`Dry-run start failed: ${e.message}`, "err");
        }
    }

    // -------------------------------------------------------------------------
    // POLLING (DISCOVERY + DRY-RUN MONITOR)
    // -------------------------------------------------------------------------
    async function pollStatus() {
        try {
            const [disc, dr] = await Promise.all([
                apiFetch("/api/discover/status"),
                apiFetch("/api/dryrun/status")
            ]);

            // Discovery Banner
            const discBanner = document.getElementById("discover-banner");
            if (disc.running || disc.phase === "completed" || disc.phase === "error" || (disc.logs && disc.logs.length > 0)) {
                discBanner.classList.remove("hidden");
                document.getElementById("disc-phase-label").textContent = `Discovery: ${disc.phase.toUpperCase()}`;
                document.getElementById("disc-current-item").textContent = disc.current_item || "";
                document.getElementById("disc-stats-label").textContent =
                    `${disc.folders_found} folders (${disc.folders_with_images} w/ E-imgs) • T1:${disc.tier1_found} T2:${disc.tier2_found}`;
                const pct = disc.total_tasks > 0 ? Math.min(100, Math.round((disc.completed_tasks / disc.total_tasks) * 100)) : 0;
                document.getElementById("disc-progress-fill").style.width = `${pct}%`;
                const dlog = document.getElementById("disc-log-box");
                dlog.textContent = (disc.logs || []).slice(-40).join("\n");
                dlog.scrollTop = dlog.scrollHeight;
            }
            if (lastDiscRunning && !disc.running) {
                loadOverview();
                loadModels();
                if (ACTIVE_MODEL) openModelDrilldown(ACTIVE_MODEL, false);
            }
            lastDiscRunning = !!disc.running;

            // Global header pill
            const pill = document.getElementById("global-run-pill");
            if (dr.running) {
                pill.className = `status-pill ${dr.paused ? "paused" : "running"}`;
                pill.innerHTML = `<span class="dot"></span>${dr.paused ? "Paused" : "Dry-Run"} ${dr.completed_boards}/${dr.total_boards}`;
            } else if (disc.running) {
                pill.className = "status-pill running";
                pill.innerHTML = `<span class="dot"></span>Discovering...`;
            } else {
                pill.className = "status-pill";
                pill.innerHTML = `<span class="dot"></span>Idle`;
            }

            // Live Monitor Tab
            document.getElementById("mon-status").textContent = String(dr.status || "idle").toUpperCase();
            document.getElementById("mon-job-id").textContent = dr.job_id || "-";
            document.getElementById("mon-boards").textContent = `${dr.completed_boards || 0} / ${dr.total_boards || 0}`;
            document.getElementById("mon-models").textContent = `Models: ${dr.completed_models || 0} / ${dr.total_models || 0}`;
            document.getElementById("mon-passfail").textContent = `${dr.pass_boards || 0} / ${dr.fail_boards || 0}`;
            document.getElementById("mon-images").textContent = `${dr.images_processed || 0} images classified`;
            document.getElementById("mon-cur-model").textContent = dr.current_model || "-";
            document.getElementById("mon-eta").textContent = dr.eta_sec !== null && dr.eta_sec !== undefined ? `ETA: ${dr.eta_sec}s` : "ETA: -";
            document.getElementById("mon-cur-folder").textContent = dr.current_folder || "No active folder";
            document.getElementById("mon-cur-image").textContent = dr.current_image || "-";
            const bPct = dr.total_boards > 0 ? Math.min(100, Math.round((dr.completed_boards / dr.total_boards) * 100)) : 0;
            document.getElementById("mon-progress-fill").style.width = `${bPct}%`;

            const logBox = document.getElementById("mon-log-box");
            if (dr.logs && dr.logs.length) {
                logBox.textContent = dr.logs.join("\n");
                logBox.scrollTop = logBox.scrollHeight;
            }

            const rtb = document.getElementById("tbody-recent-boards");
            rtb.innerHTML = (dr.recent_results || []).map(b => `
                <tr>
                    <td><strong>${esc(b.model)}</strong></td>
                    <td title="${esc(b.folder_path)}">${esc(b.folder_name)}</td>
                    <td><span class="badge ${b.final_result === "PASS" ? "pass" : "fail"}">${esc(b.final_result)}</span></td>
                    <td>${b.total_images} (${b.falsecall_count}/${b.truecall_count}/${b.unknown_count})</td>
                    <td>${Number(b.duration_sec || 0).toFixed(2)}s</td>
                </tr>
            `).join("");

            if (lastDryRunning && !dr.running) {
                toast(`Dry-run job finished: ${dr.status}`, "ok");
                loadOverview();
                loadModels();
                loadJobHistory();
                if (ACTIVE_MODEL) openModelDrilldown(ACTIVE_MODEL, false);
            }
            lastDryRunning = !!dr.running;
        } catch (e) {
            // silent transient poll failure
        }
    }

    async function loadJobHistory() {
        try {
            const data = await apiFetch("/api/dryrun/jobs");
            const tb = document.getElementById("tbody-job-history");
            tb.innerHTML = (data.jobs || []).map(j => `
                <tr>
                    <td><code>${esc(j.job_id)}</code></td>
                    <td><span class="badge ${j.status === "completed" ? "pass" : (j.status === "error" ? "fail" : "info")}">${esc(j.status)}</span></td>
                    <td>${esc(j.started_at)}</td>
                    <td>${esc(j.finished_at || "-")}</td>
                    <td>${j.completed_models}/${j.total_models}</td>
                    <td>${j.completed_boards}/${j.total_boards}</td>
                    <td>${Number(j.confidence_threshold).toFixed(2)}</td>
                    <td><a class="btn btn-secondary btn-sm" href="/api/export/ini?job_id=${encodeURIComponent(j.job_id)}">INI</a></td>
                </tr>
            `).join("");
        } catch (e) {
            toast(`Job history error: ${e.message}`, "err");
        }
    }

    // -------------------------------------------------------------------------
    // MODEL DRILL-DOWN & FEEDBACK
    // -------------------------------------------------------------------------
    async function openModelDrilldown(modelName, doSwitch = true) {
        ACTIVE_MODEL = modelName;
        if (doSwitch) switchTab("drilldown");
        try {
            const data = await apiFetch(`/api/model/${encodeURIComponent(modelName)}`);
            const m = data.model;
            document.getElementById("dd-empty-state").classList.add("hidden");
            document.getElementById("dd-content").classList.remove("hidden");
            document.getElementById("dd-title").textContent = m.model;
            document.getElementById("dd-subtitle").textContent =
                `Machines: ${m.machines.join(", ")} (Bay ${m.bays.join(", ")}) | History: ${m.min_date} to ${m.max_date} (${m.hist_total_boards} boards)`;

            document.getElementById("dd-g1-val").textContent = m.best_top1_pct !== null ? `${m.best_top1_pct}%` : (m.has_weights ? ".pt Ready" : "Untrained");
            document.getElementById("dd-g1-sub").textContent = m.has_weights
                ? `${m.weight_file} (${m.weight_size_mb} MB) • ${m.epochs} epochs`
                : "No .pt weight file found in WEIGHTS_DIR";

            document.getElementById("dd-live-gates").innerHTML = `${gatePairHtml(m.live_boards, m.live_insp_pct, m.live_gate2, m.live_gate3)} ${verdictBadge(m.live_verdict)}`;
            document.getElementById("dd-dry-gates").innerHTML = `${gatePairHtml(m.dry_boards, m.dry_insp_pct, m.dry_gate2, m.dry_gate3)} ${verdictBadge(m.dry_verdict)}`;
            document.getElementById("dd-comb-gates").innerHTML = `${gatePairHtml(m.comb_boards, m.comb_insp_pct, m.comb_gate2, m.comb_gate3)} ${verdictBadge(m.comb_verdict)}`;

            const fb = data.feedback || {};
            document.getElementById("fb-status").value = fb.status || "";
            document.getElementById("fb-engineer").value = fb.engineer || "";
            document.getElementById("fb-override").value = fb.gate_override || "";
            document.getElementById("fb-notes").value = fb.notes || "";

            // Boards table
            document.getElementById("tbody-dd-boards").innerHTML = (data.board_results || []).map(b => `
                <tr>
                    <td>${esc(b.run_date)}</td>
                    <td>${esc(b.folder_name)}</td>
                    <td>${esc(b.serial_number)}</td>
                    <td><span class="badge ${b.final_result === "PASS" ? "pass" : "fail"}">${esc(b.final_result)}</span></td>
                    <td>${b.total_images}</td>
                    <td>${b.falsecall_count}</td>
                    <td>${b.truecall_count}</td>
                    <td>${b.unknown_count}</td>
                    <td>${(Number(b.avg_conf || 0) * 100).toFixed(1)}%</td>
                    <td>${Number(b.duration_sec || 0).toFixed(2)}s</td>
                </tr>
            `).join("") || `<tr><td colspan="10" class="muted">No dry-run board results yet.</td></tr>`;

            // Discovered folders table
            document.getElementById("tbody-dd-folders").innerHTML = (data.discovered_folders || []).map(f => `
                <tr>
                    <td>${esc(f.run_date)}</td>
                    <td>${esc(f.machine)}</td>
                    <td>${esc(f.folder_name)}</td>
                    <td>${f.e_img_count}</td>
                    <td><code>${esc(f.source)}</code></td>
                    <td class="muted">${esc(f.folder_path)}</td>
                </tr>
            `).join("") || `<tr><td colspan="6" class="muted">No discovered folders yet. Click Discover Folders above.</td></tr>`;

            // Image grid
            const imgs = data.image_results || [];
            document.getElementById("dd-img-count").textContent = `${imgs.length} images`;
            const grid = document.getElementById("dd-image-grid");
            if (!imgs.length) {
                grid.innerHTML = `<div class="muted">No classified E-images recorded yet. Run dry-run to populate image reviews.</div>`;
            } else {
                grid.innerHTML = imgs.slice(0, 120).map(ir => {
                    const url = `/api/image?path=${encodeURIComponent(ir.image_path)}`;
                    const lbl = ir.human_label || "";
                    const ovr = ir.is_3d_override ? `<span class="badge fail">3D OVERRIDE</span>` : "";
                    return `
                        <div class="img-card" data-img-id="${ir.id}">
                            <img src="${url}" loading="lazy" alt="${esc(ir.image_name)}" data-title="${esc(ir.image_name)}" data-meta="${esc(ir.folder_name)} | ${esc(ir.predicted_class)} (${(ir.confidence * 100).toFixed(1)}%) | REP: ${esc(ir.rep_defect || '-')}">
                            <div class="img-card-body">
                                <div class="img-title" title="${esc(ir.image_name)}">${esc(ir.image_name)}</div>
                                <div>
                                    <span class="badge ${ir.result_status === "PASS" ? "pass" : "fail"}">${esc(ir.predicted_class)} ${(ir.confidence * 100).toFixed(1)}%</span>
                                    ${ovr}
                                </div>
                                <div class="muted">RefDes: ${esc(ir.refdes || "-")} &bull; REP: ${esc(ir.rep_defect || "-")}</div>
                                <div class="img-review-btns">
                                    <button class="rev-btn correct ${lbl === "correct" ? "active" : ""}" data-lbl="correct">Correct</button>
                                    <button class="rev-btn false_positive ${lbl === "false_positive" ? "active" : ""}" data-lbl="false_positive">FP</button>
                                    <button class="rev-btn false_negative ${lbl === "false_negative" ? "active" : ""}" data-lbl="false_negative">FN</button>
                                    <button class="rev-btn unclear ${lbl === "unclear" ? "active" : ""}" data-lbl="unclear">?</button>
                                </div>
                            </div>
                        </div>`;
                }).join("");

                grid.querySelectorAll("img").forEach(im => {
                    im.addEventListener("click", () => {
                        document.getElementById("img-modal-src").src = im.src;
                        document.getElementById("img-modal-title").textContent = im.dataset.title;
                        document.getElementById("img-modal-meta").textContent = im.dataset.meta;
                        document.getElementById("img-modal").classList.remove("hidden");
                    });
                });
                grid.querySelectorAll(".rev-btn").forEach(btn => {
                    btn.addEventListener("click", async () => {
                        const card = btn.closest(".img-card");
                        const image_id = Number(card.dataset.imgId);
                        const human_label = btn.dataset.lbl;
                        try {
                            await apiFetch("/api/feedback/image", {
                                method: "POST",
                                headers: { "Content-Type": "application/json" },
                                body: JSON.stringify({ image_id, human_label })
                            });
                            card.querySelectorAll(".rev-btn").forEach(b => b.classList.remove("active"));
                            btn.classList.add("active");
                            toast(`Saved image label: ${human_label}`, "ok");
                        } catch (e) {
                            toast(`Image feedback error: ${e.message}`, "err");
                        }
                    });
                });
            }
        } catch (e) {
            toast(`Drill-down error: ${e.message}`, "err");
        }
    }

    // -------------------------------------------------------------------------
    // DIRECT NETWORK EXPLORER & SETTINGS
    // -------------------------------------------------------------------------
    async function browseNetwork() {
        const archive_root = document.getElementById("exp-root").value;
        const date = document.getElementById("exp-date").value;
        const machine = document.getElementById("exp-machine").value.trim();
        document.getElementById("exp-summary").textContent = "Scanning network folder...";
        try {
            const url = `/api/browse_network?archive_root=${encodeURIComponent(archive_root)}&date=${encodeURIComponent(date)}&machine=${encodeURIComponent(machine)}&limit=120`;
            const data = await apiFetch(url);
            EXPLORER_FOLDERS = data.folders || [];
            if (!data.exists) {
                document.getElementById("exp-summary").textContent = `Folder not found: ${data.day_dir}`;
                document.getElementById("tbody-exp-folders").innerHTML = "";
                return;
            }
            const machTxt = (data.machines || []).map(x => `${x.machine} (${x.count})`).join(", ");
            document.getElementById("exp-summary").textContent = `${data.day_dir} — ${data.total_folders} total folders | Machines: ${machTxt}`;
            document.getElementById("tbody-exp-folders").innerHTML = EXPLORER_FOLDERS.map((f, idx) => `
                <tr>
                    <td><input type="checkbox" class="exp-chk" data-idx="${idx}" ${f.has_weights ? "" : "disabled"}></td>
                    <td><strong>${esc(f.machine)}</strong></td>
                    <td>${esc(f.folder_name)}</td>
                    <td>${esc(f.model || "-")}</td>
                    <td>${f.e_img_count}</td>
                    <td>${f.has_weights ? `<span class="badge pass">YES</span>` : `<span class="badge fail">NO</span>`}</td>
                    <td>${f.in_aoi_history ? `<span class="badge info">YES</span>` : `<span class="muted">No</span>`}</td>
                </tr>
            `).join("");
        } catch (e) {
            toast(`Browse failed: ${e.message}`, "err");
        }
    }

    async function loadSettings() {
        try {
            const data = await apiFetch("/api/settings");
            const s = data.settings || {};
            document.querySelectorAll("#settings-form [data-key]").forEach(el => {
                const k = el.dataset.key;
                if (el.type === "checkbox") el.checked = !!s[k];
                else if (Array.isArray(s[k])) el.value = s[k].join("\n");
                else el.value = s[k] ?? "";
            });
        } catch (e) {
            toast(`Settings load error: ${e.message}`, "err");
        }
    }

    async function saveSettings() {
        const payload = {};
        document.querySelectorAll("#settings-form [data-key]").forEach(el => {
            const k = el.dataset.key;
            if (el.type === "checkbox") payload[k] = el.checked;
            else payload[k] = el.value;
        });
        try {
            const res = await apiFetch("/api/settings", {
                method: "POST",
                headers: { "Content-Type": "application/json" },
                body: JSON.stringify(payload)
            });
            const selRoot = document.getElementById("exp-root");
            selRoot.innerHTML = (res.archive_roots || []).map(r => `<option value="${esc(r)}">${esc(r)}</option>`).join("");
            toast("Settings saved successfully!", "ok");
        } catch (e) {
            toast(`Save settings error: ${e.message}`, "err");
        }
    }

    async function testPaths() {
        try {
            const res = await apiFetch("/api/settings/test_paths", { method: "POST" });
            const box = document.getElementById("path-health-results");
            const entries = Object.entries(res.checks || {}).concat(
                Object.entries(res.secondary_archive_roots || {}).map(([k, v]) => [`sec:${k}`, v])
            );
            box.innerHTML = entries.map(([k, ok]) =>
                `<span class="badge ${ok ? "pass" : "fail"}">${ok ? "OK" : "UNREACHABLE"} • ${esc(k)}</span>`
            ).join("");
        } catch (e) {
            toast(`Path test error: ${e.message}`, "err");
        }
    }

    // -------------------------------------------------------------------------
    // EVENT BINDINGS
    // -------------------------------------------------------------------------
    document.addEventListener("DOMContentLoaded", () => {
        // Tabs
        document.querySelectorAll(".tab-btn").forEach(btn => {
            btn.addEventListener("click", () => switchTab(btn.dataset.tab));
        });

        // Theme toggle
        document.getElementById("btn-theme-toggle").addEventListener("click", () => {
            const html = document.documentElement;
            html.setAttribute("data-theme", html.getAttribute("data-theme") === "light" ? "dark" : "light");
            loadOverview();
        });

        // Overview refresh
        document.getElementById("btn-refresh-all").addEventListener("click", async () => {
            toast("Reloading AOI Excel, weights, metrics, and summary INIs...");
            try {
                await apiFetch("/api/reload_excel", { method: "POST" });
                await Promise.all([loadOverview(), loadModels()]);
                toast("Data refreshed!", "ok");
            } catch (e) {
                toast(`Refresh error: ${e.message}`, "err");
            }
        });

        // Upload new Excel
        document.getElementById("input-upload-excel").addEventListener("change", async (ev) => {
            const file = ev.target.files[0];
            if (!file) return;
            const fd = new FormData();
            fd.append("file", file);
            try {
                const res = await apiFetch("/api/reload_excel", { method: "POST", body: fd });
                toast(`Uploaded ${file.name}: ${res.models} models (${res.rows} rows)`, "ok");
                await Promise.all([loadOverview(), loadModels()]);
            } catch (e) {
                toast(`Upload failed: ${e.message}`, "err");
            }
        });

        // Filters
        ["flt-search", "flt-machine", "flt-trained", "flt-discovered", "flt-dry-tested", "flt-verdict", "flt-fb"].forEach(id => {
            document.getElementById(id).addEventListener("input", applyModelFilters);
            document.getElementById(id).addEventListener("change", applyModelFilters);
        });

        // Selection helpers
        document.getElementById("chk-select-all").addEventListener("change", (ev) => {
            FILTERED_MODELS.slice(0, 400).forEach(m => {
                if (ev.target.checked) SELECTED_MODELS.add(m.model);
                else SELECTED_MODELS.delete(m.model);
            });
            applyModelFilters();
        });
        document.getElementById("btn-select-ready").addEventListener("click", () => {
            SELECTED_MODELS.clear();
            FILTERED_MODELS.filter(m => m.has_weights && m.discovered_folders > 0).forEach(m => SELECTED_MODELS.add(m.model));
            applyModelFilters();
            toast(`Selected ${SELECTED_MODELS.size} trained model(s) with discovered folders.`);
        });
        document.getElementById("btn-clear-sel").addEventListener("click", () => {
            SELECTED_MODELS.clear();
            document.getElementById("chk-select-all").checked = false;
            applyModelFilters();
        });

        // Discovery & dry-run actions
        document.getElementById("btn-discover-selected").addEventListener("click", () => {
            if (!SELECTED_MODELS.size) return toast("Select at least 1 model first.", "err");
            triggerDiscovery([...SELECTED_MODELS]);
        });
        document.getElementById("btn-discover-all-trained").addEventListener("click", () => triggerDiscovery(null));
        document.getElementById("btn-stop-discover").addEventListener("click", () => apiFetch("/api/discover/stop", { method: "POST" }));
        document.getElementById("btn-run-selected").addEventListener("click", () => {
            if (!SELECTED_MODELS.size) return toast("Select at least 1 model first.", "err");
            triggerDryRun([...SELECTED_MODELS]);
        });

        // Monitor controls
        document.getElementById("btn-job-pause").addEventListener("click", () => apiFetch("/api/dryrun/pause", { method: "POST" }));
        document.getElementById("btn-job-resume").addEventListener("click", () => apiFetch("/api/dryrun/resume", { method: "POST" }));
        document.getElementById("btn-job-stop").addEventListener("click", () => apiFetch("/api/dryrun/stop", { method: "POST" }));

        // Drill-down buttons
        document.getElementById("btn-dd-discover").addEventListener("click", () => {
            if (ACTIVE_MODEL) triggerDiscovery([ACTIVE_MODEL]);
        });
        document.getElementById("btn-dd-dryrun").addEventListener("click", () => {
            if (ACTIVE_MODEL) triggerDryRun([ACTIVE_MODEL]);
        });
        document.getElementById("btn-save-model-fb").addEventListener("click", async () => {
            if (!ACTIVE_MODEL) return;
            try {
                await apiFetch("/api/feedback/model", {
                    method: "POST",
                    headers: { "Content-Type": "application/json" },
                    body: JSON.stringify({
                        model: ACTIVE_MODEL,
                        status: document.getElementById("fb-status").value,
                        engineer: document.getElementById("fb-engineer").value,
                        gate_override: document.getElementById("fb-override").value,
                        notes: document.getElementById("fb-notes").value
                    })
                });
                toast("Model feedback saved!", "ok");
                loadModels();
            } catch (e) {
                toast(`Feedback save failed: ${e.message}`, "err");
            }
        });

        // Explorer
        document.getElementById("btn-exp-browse").addEventListener("click", browseNetwork);
        document.getElementById("chk-exp-all").addEventListener("change", (ev) => {
            document.querySelectorAll(".exp-chk:not(:disabled)").forEach(c => c.checked = ev.target.checked);
        });
        document.getElementById("btn-exp-dryrun").addEventListener("click", () => {
            const picked = [...document.querySelectorAll(".exp-chk:checked")].map(c => EXPLORER_FOLDERS[Number(c.dataset.idx)]);
            if (!picked.length) return toast("Check at least 1 folder with trained .pt weight.", "err");
            triggerDryRun(null, picked);
        });

        // Settings
        document.getElementById("btn-save-settings").addEventListener("click", saveSettings);
        document.getElementById("btn-test-paths").addEventListener("click", testPaths);

        // Modal close
        document.getElementById("img-modal-close").addEventListener("click", () => document.getElementById("img-modal").classList.add("hidden"));
        document.getElementById("img-modal-btn-close").addEventListener("click", () => document.getElementById("img-modal").classList.add("hidden"));

        // Initial load & live poller
        loadOverview();
        loadModels();
        loadJobHistory();
        pollStatus();
        pollTimer = setInterval(pollStatus, 2500);
    });
})();
