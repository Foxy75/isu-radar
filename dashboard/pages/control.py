"""Control page: run jobs, edit schedule/portals/.env, manage containers."""

from __future__ import annotations

import streamlit as st

from dashboard import ops
from dashboard.theme import page_banner, page_header, status_pill
from dashboard.ui_ops import python_args, run_action, show_last_log

_SERVICES = ["db", "pipeline", "dashboard"]

_SETTING_HELP: dict[str, str] = {
    "POSTGRES_PORT": "Port host yang dipetakan ke Postgres 5432.",
    "DATABASE_URL": "Harus diawali postgresql+psycopg://user:pass@host:port/db.",
    "EMBED_MODEL_DIR": "Folder lokal opsional berisi tokenizer.json + model ONNX.",
    "EMBED_ONNX_REPO": "Repo mirror Hugging Face opsional untuk model embedding.",
    "EMBED_BATCH_SIZE": "Jumlah teks per batch embedding ONNX.",
    "NER_ONNX_REPO": "Repo Hugging Face untuk model NER (kosong = default).",
    "NER_MODEL_DIR": "Folder lokal opsional berisi model NER ONNX.",
    "SENTIMENT_ONNX_REPO": "Repo Hugging Face untuk model sentimen (kosong = tidak ada).",
    "SENTIMENT_MODEL_DIR": "Folder lokal model sentimen ONNX atau file .pkl TF-IDF.",
    "SENTIMENT_BACKEND": "onnx atau tfidf.",
    "SENTIMENT_BATCH_SIZE": "Jumlah artikel per batch klasifikasi sentimen.",
    "TOPICS_WINDOW_DAYS": "Jendela hari liputan untuk clustering topik.",
    "TOPICS_MIN_CLUSTER_SIZE": "Ukuran cluster minimum HDBSCAN.",
    "TOPICS_N_COMPONENTS": "Dimensi reduksi UMAP sebelum clustering.",
    "TOPICS_TOP_N_WORDS": "Jumlah kata kunci per topik.",
    "ALERT_LOOKBACK_DAYS": "Jumlah hari baseline deteksi lonjakan.",
    "ALERT_K_STD": "Ambang kelipatan simpangan baku di atas baseline.",
    "ALERT_MIN_COUNT": "Jumlah artikel minimum agar lonjakan dianggap sinyal.",
    "ALERT_COOLDOWN_HOURS": "Jeda jam sebelum subjek yang sama bisa memicu lagi.",
    "ALERT_METHOD": "zscore atau ewma.",
    "ALERT_EWMA_ALPHA": "Bobot penghalusan EWMA (0.01–1.0).",
    "WE_MIN_ARTICLES": "Minimal artikel yang memuat kata agar masuk daftar populer.",
    "WE_MIN_WORD_LEN": "Panjang minimum kata untuk daftar kata populer.",
    "WE_TOP_WORDS_LIMIT": "Maksimum kata populer yang ditampilkan.",
    "WE_MAX_EXCERPTS": "Maksimum kutipan per artikel pada hasil Word Explorer.",
    "WE_CONTEXT_CHARS": "Radius karakter konteks di sekitar kata yang dicari.",
    "WE_WHOLE_WORD": "true = cocokkan kata utuh saja.",
    "WE_SORT_BY": "hits (paling banyak kecocokan) atau recent (terbaru).",
}


def _flash(kind: str, message: str) -> None:
    st.session_state["ops_flash"] = (kind, message)


def _jobs_section() -> None:
    st.caption(
        "Jobs run in the same Python environment as this dashboard. Output streams "
        "live below the header and stays available as the last action."
    )
    running = bool(st.session_state.get("ops_job_running"))
    c1, c2, c3 = st.columns(3)
    if c1.button("Crawl Now", disabled=running, use_container_width=True):
        run_action("Crawl", python_args("pipeline.crawl"))
    if c2.button("Topics", disabled=running, use_container_width=True):
        run_action("Topics", python_args("nlp.topics"))
    if c3.button("Alerts", disabled=running, use_container_width=True):
        run_action("Alerts", python_args("alerts.run"))

    st.divider()
    stage = st.selectbox(
        "NLP stage",
        ["all", "ner", "sentiment", "embeddings"],
        index=0,
        help="NER extracts entities, sentiment scores articles, embeddings power "
        "topics and similarity.",
    )
    c4, c5 = st.columns(2)
    if c4.button("Run NLP", disabled=running, use_container_width=True):
        args = python_args("nlp.run")
        if stage != "all":
            args += ["--stages", stage]
        run_action(f"NLP ({stage})", args)
    if c5.button("Full Cycle", disabled=running, use_container_width=True):
        run_action(
            "Full Cycle (crawl → NLP → topics → alerts)",
            python_args("scheduler.jobs", "--once"),
        )
    st.caption(
        "Full Cycle runs crawl, NLP, topic clustering, and spike alerts once in "
        "sequence. Crawl can take several minutes depending on portals."
    )


def _scheduler_section() -> None:
    env = ops.read_env()

    def _int(key: str, default: int) -> int:
        try:
            return int(env.get(key) or default)
        except ValueError:
            return default

    st.caption(
        "Schedule values are saved to .env. The local scheduler is not a background "
        "service by default; start the pipeline container in Containers to run it "
        "continuously, or use Jobs > Full Cycle manually."
    )
    with st.form("scheduler_form"):
        c1, c2 = st.columns(2)
        crawl = c1.number_input(
            "Crawl interval (minutes)",
            min_value=1,
            max_value=1440,
            value=_int("CRAWL_INTERVAL_MINUTES", 60),
        )
        nlp = c1.number_input(
            "NLP interval (minutes)",
            min_value=1,
            max_value=1440,
            value=_int("NLP_INTERVAL_MINUTES", 60),
        )
        alerts = c2.number_input(
            "Alerts interval (minutes)",
            min_value=1,
            max_value=1440,
            value=_int("ALERTS_INTERVAL_MINUTES", 60),
        )
        hour = c2.number_input(
            "Topics hour (UTC)",
            min_value=0,
            max_value=23,
            value=_int("TOPICS_CRON_HOUR", 2),
        )
        minute = c2.number_input(
            "Topics minute",
            min_value=0,
            max_value=59,
            value=_int("TOPICS_CRON_MINUTE", 0),
        )
        submitted = st.form_submit_button("Save schedule")
    if submitted:
        try:
            ops.save_env(
                {
                    "CRAWL_INTERVAL_MINUTES": str(int(crawl)),
                    "NLP_INTERVAL_MINUTES": str(int(nlp)),
                    "ALERTS_INTERVAL_MINUTES": str(int(alerts)),
                    "TOPICS_CRON_HOUR": str(int(hour)),
                    "TOPICS_CRON_MINUTE": str(int(minute)),
                }
            )
        except ValueError as error:
            st.error(str(error))
        else:
            _flash(
                "success",
                "Schedule saved to .env. Restart the pipeline container to apply it.",
            )
            st.rerun()

    st.divider()
    st.caption(
        "The pipeline container runs `python -m scheduler.jobs` with Docker's "
        "DATABASE_URL. Rebuild/start it from Containers after changing settings."
    )
    if st.button("Restart pipeline container"):
        run_action(
            "Restart pipeline container",
            ops.compose_service_action("pipeline", "restart"),
        )


def _portal_section() -> None:
    names = ops.list_portal_names()
    if not names:
        st.info("No portal YAML files found in spiders/configs.")

    if names:
        selected = st.selectbox("Portal", names, key="portal_select")
        path = ops.portal_path(selected)
        try:
            from spiders.config import load_config

            current_config = load_config(path)
            active = bool(current_config.is_active)
        except Exception as error:  # noqa: BLE001
            active = False
            st.error(f"Current YAML is invalid: {error}")

        c1, c2 = st.columns([2, 1])
        with c1:
            active_value = st.checkbox(
                "is_active",
                value=active,
                key=f"portal_active_{selected}",
                help="Inactive portals are skipped by crawls.",
            )
        with c2:
            if st.button("Save active status", use_container_width=True):
                try:
                    ops.toggle_portal_active(selected, active_value)
                except Exception as error:  # noqa: BLE001
                    st.error(str(error))
                else:
                    _flash("success", f"Portal {selected}: is_active={active_value}.")
                    st.rerun()

        text = ops.read_portal_text(selected)
        edited = st.text_area(
            "YAML configuration",
            value=text,
            height=420,
            key=f"portal_yaml_{selected}",
            help="Edit selectors, URLs, delays, and limits. Validated before save.",
        )
        if st.button("Validate & Save YAML"):
            try:
                ops.save_portal_yaml(selected, edited)
            except Exception as error:  # noqa: BLE001
                st.error(f"Validation failed: {error}")
            else:
                _flash("success", f"Portal YAML saved: {selected}.yaml")
                st.rerun()

    with st.expander("Add portal"):
        with st.form("add_portal_form"):
            c1, c2 = st.columns(2)
            name = c1.text_input("Name (lowercase, digits, underscore)", key="np_name")
            source_name = c2.text_input("Source name (displayed)", key="np_source")
            base_url = c1.text_input("Base URL", placeholder="https://example.com")
            domains = c2.text_input(
                "Allowed domains (comma separated)", placeholder="example.com"
            )
            dtype = c1.selectbox(
                "Discovery type", ["listing", "rss", "sitemap"], key="np_type"
            )
            link_selector = c2.text_input(
                "Link selector (listing only)", placeholder="article a"
            )
            urls_text = st.text_area(
                "Start URLs (one per line)",
                placeholder="https://example.com/indeks",
            )
            c3, c4 = st.columns(2)
            title_sel = c3.text_input("Title selector (CSS)", placeholder="h1")
            body_sel = c4.text_input("Body selector (CSS)", placeholder="article")
            c5, c6 = st.columns(2)
            max_articles = c5.number_input("Max articles", min_value=1, max_value=200, value=20)
            delay = c6.number_input(
                "Download delay (seconds)", min_value=0.0, max_value=60.0, value=1.0
            )
            new_active = st.checkbox("Active", value=True)
            add_submitted = st.form_submit_button("Validate & Add portal")
        if add_submitted:
            start_urls = [line.strip() for line in urls_text.splitlines() if line.strip()]
            data: dict[str, object] = {
                "name": name.strip(),
                "source_name": source_name.strip(),
                "base_url": base_url.strip(),
                "start_urls": start_urls,
                "discovery": {"type": dtype, "urls": start_urls},
                "allowed_domains": [
                    part.strip().lower()
                    for part in domains.split(",")
                    if part.strip()
                ],
                "max_articles": int(max_articles),
                "download_delay": float(delay),
                "is_active": bool(new_active),
                "selectors": {
                    "title": title_sel.strip(),
                    "body": body_sel.strip() or None,
                },
            }
            if dtype == "listing":
                data["link_selector"] = link_selector.strip()
            try:
                ops.add_portal(data)
            except Exception as error:  # noqa: BLE001
                st.error(f"Validation failed: {error}")
            else:
                _flash("success", f"Portal added: {name.strip()}.yaml")
                st.rerun()


def _settings_section() -> None:
    env = ops.effective_env()
    st.caption(
        "Semua pengaturan tersimpan ke .env dan dapat diubah dari web. "
        "Mulai ulang start.bat (koneksi DB dashboard lokal) dan/atau container "
        "pipeline setelah menyimpan."
    )
    with st.form("settings_form"):
        values: dict[str, str] = {}
        for group_title, keys in ops.SETTING_GROUPS:
            st.markdown(f"#### {group_title}")
            cols = st.columns(2)
            for index, key in enumerate(keys):
                col = cols[index % 2]
                raw = env.get(key, ops.env_default(key))
                help_text = _SETTING_HELP.get(key)
                kind = ops.setting_kind(key)
                widget_key = f"setting_{key}"
                if kind == "int":
                    low, high = ops.int_bounds(key)
                    try:
                        current_int = int(raw)
                    except ValueError:
                        current_int = int(ops.env_default(key))
                    values[key] = str(
                        col.number_input(
                            key,
                            min_value=low,
                            max_value=high,
                            value=min(max(current_int, low), high),
                            step=1,
                            help=help_text,
                            key=widget_key,
                        )
                    )
                elif kind == "float":
                    low_f, high_f = ops.float_bounds(key)
                    try:
                        current_f = float(raw)
                    except ValueError:
                        current_f = float(ops.env_default(key))
                    values[key] = str(
                        col.number_input(
                            key,
                            min_value=low_f,
                            max_value=high_f,
                            value=min(max(current_f, low_f), high_f),
                            step=0.05,
                            help=help_text,
                            key=widget_key,
                        )
                    )
                elif kind == "bool":
                    values[key] = (
                        "true"
                        if col.checkbox(
                            key,
                            value=ops.as_bool(raw),
                            help=help_text,
                            key=widget_key,
                        )
                        else "false"
                    )
                elif kind == "enum":
                    options = ops.enum_options(key)
                    current = str(raw).strip().lower()
                    idx = options.index(current) if current in options else 0
                    values[key] = str(
                        col.selectbox(
                            key,
                            options,
                            index=idx,
                            help=help_text,
                            key=widget_key,
                        )
                    )
                else:
                    secret = key in {"POSTGRES_PASSWORD", "DATABASE_URL"}
                    values[key] = str(
                        col.text_input(
                            key,
                            value=raw,
                            type="password" if secret else "default",
                            help=help_text,
                            key=widget_key,
                        )
                    )
        saved = st.form_submit_button("Simpan pengaturan")
    if saved:
        try:
            ops.save_env(values)
        except ValueError as error:
            st.error(str(error))
        else:
            _flash(
                "success",
                "Pengaturan disimpan ke .env. Mulai ulang start.bat dan/atau "
                "container pipeline untuk menerapkannya.",
            )
            st.rerun()


def _containers_section() -> None:
    st.caption(
        "Docker Compose services from docker-compose.yml. The local dashboard "
        "already uses port 8501, so do not start the `dashboard` container while "
        "this local dashboard is running."
    )
    cli_probe = ops.probe_docker()
    st.markdown(
        status_pill("DOCKER", cli_probe.status, cli_probe.detail),
        unsafe_allow_html=True,
    )
    if not cli_probe.ok:
        st.info(f"{cli_probe.detail} {cli_probe.fix}")
        return

    code, output = ops.run_capture([*ops.docker_compose_args(), "ps"], timeout=20)
    st.code(output or "(no containers)", language="text")

    service = st.selectbox("Service", _SERVICES, key="container_service")
    c1, c2, c3 = st.columns(3)
    running = bool(st.session_state.get("ops_job_running"))
    if c1.button("Up", disabled=running, use_container_width=True):
        run_action(
            f"Compose up {service}", ops.compose_service_action(service, "up")
        )
    if c2.button("Restart", disabled=running, use_container_width=True):
        run_action(
            f"Compose restart {service}",
            ops.compose_service_action(service, "restart"),
        )
    if c3.button("Stop", disabled=running, use_container_width=True):
        run_action(
            f"Compose stop {service}", ops.compose_service_action(service, "stop")
        )

    st.divider()
    logs_service = st.selectbox("Logs service", _SERVICES, key="logs_service")
    if st.button(f"Load last 100 log lines ({logs_service})"):
        code, output = ops.run_capture(
            [*ops.docker_compose_args(), "logs", "--tail", "100", logs_service],
            timeout=20,
        )
        st.session_state["ops_container_logs"] = output
        if code != 0:
            st.warning(f"docker compose logs exited with code {code}.")
    container_logs = st.session_state.get("ops_container_logs")
    if container_logs:
        st.code("\n".join(container_logs.splitlines()[-300:]), language="text")
        for hint in ops.troubleshoot(container_logs):
            st.warning(f"**{hint['cause']}** — {hint['fix']}")


page_header(
    "OPERASIONAL LOKAL // KONTROL",
    "Pusat Kontrol",
    "Jalankan job pipeline, ubah jadwal dan portal, atur semua pengaturan .env, "
    "serta kelola layanan Docker dari satu halaman lokal.",
)
page_banner(
    "control",
    "Pusat Kontrol menjalankan job pipeline, mengatur jadwal, portal, semua "
    "pengaturan .env, dan container Docker.",
)

flash = st.session_state.pop("ops_flash", None)
if flash:
    kind, message = flash
    getattr(st, kind, st.info)(message)

show_last_log()

section = st.radio(
    "Bagian kontrol",
    ["Pekerjaan", "Jadwal", "Portal", "Pengaturan", "Kontainer"],
    horizontal=True,
    label_visibility="collapsed",
    key="control_section",
)
if section == "Pekerjaan":
    _jobs_section()
elif section == "Jadwal":
    _scheduler_section()
elif section == "Portal":
    _portal_section()
elif section == "Pengaturan":
    _settings_section()
else:
    _containers_section()
