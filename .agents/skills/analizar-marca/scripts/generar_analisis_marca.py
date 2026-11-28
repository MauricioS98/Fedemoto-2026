# -*- coding: utf-8 -*-
"""
Motor universal de Inteligencia Deportiva y Comercial por Marca — FEDEMOTO.
Genera un Informe Ejecutivo en PDF de alta calidad editorial para cualquier marca OEM,
conjunto de categorías (específicas o automáticas) y campeonato o modalidad completa.

Uso rápido:
  python ".agents/skills/analizar-marca/scripts/generar_analisis_marca.py" ^
    --marca "Bajaj" ^
    --ambito "GP Colombia" ^
    --categorias "Pulsar NS 200 FI, 220cc 4T, Street Race 250, CRS Novatos, CRS Expertos"

  python ".agents/skills/analizar-marca/scripts/generar_analisis_marca.py" ^
    --marca "KTM" --ambito "Enduro"

  python ".agents/skills/analizar-marca/scripts/generar_analisis_marca.py" --list

Autor institucional: Mauricio Sánchez Aguilar · Jefe de Cronometraje — Comisión de Juzgamiento FEDEMOTO
Correo oficial: cronometraje@fedemoto.org
"""

import argparse
import csv
import io
import json
import os
import re
import sys
import unicodedata
from collections import Counter, defaultdict

import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
import numpy as np
from PIL import Image as PILImage

from reportlab.lib import colors
from reportlab.lib.enums import TA_CENTER, TA_JUSTIFY, TA_LEFT, TA_RIGHT
from reportlab.lib.pagesizes import A4
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.units import mm
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import (
    BaseDocTemplate,
    Frame,
    Image,
    KeepTogether,
    PageBreak,
    PageTemplate,
    Paragraph,
    Spacer,
    Table,
    TableStyle,
)

SCRIPT_DIR = os.path.dirname(os.path.abspath(__file__))
ROOT_DIR = os.path.normpath(os.path.join(SCRIPT_DIR, "..", "..", "..", ".."))
INFORMES_DIR = os.path.join(ROOT_DIR, "Informes")
GEN_DIR = os.path.join(ROOT_DIR, "Resultados generales")
GP_VALIDAS_DIR = os.path.join(ROOT_DIR, "Resultados_validas", "GP Colombia")

for p in (INFORMES_DIR, GEN_DIR, GP_VALIDAS_DIR):
    if p not in sys.path:
        sys.path.insert(0, p)

import generar_informe_anual_2026 as gia  # noqa: E402
import generar_resultados_generales as grg  # noqa: E402
import generar_valida_i_gp_vitrix as gp1  # noqa: E402
import generar_valida_ii_gp_bmw as gp2  # noqa: E402
import generar_valida_iii_gp_irc as gp3  # noqa: E402

LOGO_PATH = os.path.join(ROOT_DIR, "fedemoto-logo.png")

# Paleta institucional FEDEMOTO
C_NAVY = colors.HexColor("#123E92")
C_NAVY_DARK = colors.HexColor("#0B2861")
C_ACCENT_BLUE = colors.HexColor("#0056B3")
C_BRAND_LIGHT = colors.HexColor("#E8F1FD")
C_GOLD = colors.HexColor("#F7C31D")
C_GOLD_SOFT = colors.HexColor("#FFFBEB")
C_GOLD_BORDER = colors.HexColor("#F59E0B")
C_SLATE_900 = colors.HexColor("#0F172A")
C_SLATE_700 = colors.HexColor("#334155")
C_SLATE_500 = colors.HexColor("#64748B")
C_SLATE_200 = colors.HexColor("#E2E8F0")
C_SLATE_100 = colors.HexColor("#F1F5F9")
C_SLATE_50 = colors.HexColor("#F8FAFC")
C_WHITE = colors.white

ROMAN_NUMS = ["I", "II", "III", "IV", "V", "VI", "VII", "VIII"]


def register_fonts():
    win_fonts = r"C:\Windows\Fonts"
    candidates = [
        ("SegoeUI", "segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf"),
        ("Calibri", "calibri.ttf", "calibrib.ttf", "calibrii.ttf"),
        ("Arial", "arial.ttf", "arialbd.ttf", "ariali.ttf"),
    ]
    for fam, reg, bold, ital in candidates:
        rp = os.path.join(win_fonts, reg)
        bp = os.path.join(win_fonts, bold)
        ip = os.path.join(win_fonts, ital)
        if os.path.isfile(rp) and os.path.isfile(bp):
            pdfmetrics.registerFont(TTFont(fam, rp))
            pdfmetrics.registerFont(TTFont(f"{fam}-Bold", bp))
            pdfmetrics.registerFont(TTFont(f"{fam}-Italic", ip if os.path.isfile(ip) else rp))
            return fam, f"{fam}-Bold", f"{fam}-Italic"
    return "Helvetica", "Helvetica-Bold", "Helvetica-Oblique"


FONT_REG, FONT_BOLD, FONT_ITAL = register_fonts()


def fold_key(text):
    s = "".join(c for c in unicodedata.normalize("NFD", str(text or "")) if unicodedata.category(c) != "Mn")
    return re.sub(r"[^a-z0-9]+", "", s.lower())


def slug_safe(text):
    s = "".join(c for c in unicodedata.normalize("NFD", str(text or "")) if unicodedata.category(c) != "Mn")
    s = re.sub(r"[^A-Za-z0-9]+", "_", s.strip())
    return s.strip("_")


def clean_person_name(raw):
    s = " ".join(str(raw or "").strip().split())
    if not s:
        return ""
    out = []
    for w in s.split():
        if len(w) <= 2 and w.endswith("."):
            out.append(w.upper())
        else:
            out.append(w[0].upper() + w[1:].lower())
    return " ".join(out)


def fmt_pts(val):
    if val is None:
        return "—"
    f = float(val)
    return str(int(f)) if abs(f - int(f)) < 1e-6 else f"{f:.1f}"


def fmt_pct(val):
    return f"{val:.1f}%".replace(".", ",")


def time_to_sec(t):
    s = str(t or "").strip()
    if not s:
        return None
    if re.match(r"^\d+:\d{2}(\.\d+)?$", s):
        p = s.split(":")
        return int(p[0]) * 60 + float(p[1])
    if re.match(r"^\d{1,2}\.\d+$", s):
        return float(s)
    return None


def resolve_scope(scope_raw):
    """
    Resuelve un campeonato específico o una modalidad completa (1S + 2S).
    Retorna (scope_title, scope_subtitle, modalidad_principal, champs_list, default_out_dir, file_slug).
    """
    q = fold_key(scope_raw)
    if not q:
        raise ValueError("Debe especificar --ambito (campeonato o modalidad).")

    # Coincidencia directa por ID de campeonato
    by_id = {fold_key(c["id"]): c for c in grg.CHAMPIONSHIPS}
    if q in by_id:
        c = by_id[q]
        mod = c["modalidad"]
        sem = c["campeonato"]
        out_dir = os.path.join(INFORMES_DIR, mod, sem) if "semestre" in sem.lower() else os.path.join(INFORMES_DIR, mod)
        return (
            f"{mod.upper()} — {sem.upper()}",
            f"{mod} ({sem})",
            mod,
            [c],
            out_dir,
            slug_safe(f"{mod}_{sem}_2026"),
        )

    # Alias de semestre
    has_1s = any(k in q for k in ("1s", "primersemestre", "1semestre", "semestre1", "i_semestre"))
    has_2s = any(k in q for k in ("2s", "segundosemestre", "2semestre", "semestre2", "ii_semestre"))

    mod_match = None
    if "gp" in q or "gpcolombia" in q:
        mod_match = "GP Colombia"
    elif "enduro" in q:
        mod_match = "Enduro"
    elif "motocross" in q or q.startswith("mx") or "mx" in q:
        mod_match = "Motocross"
    elif "velotierra" in q or q.startswith("vt") or "vt" in q:
        mod_match = "Velotierra"
    elif "velocidad" in q or "kartodromo" in q:
        mod_match = "Velocidad"

    if not mod_match:
        valid_opts = [c["id"] for c in grg.CHAMPIONSHIPS] + ["Enduro", "GP Colombia", "Motocross", "Velocidad", "Velotierra"]
        raise ValueError(f"No se reconoció el ámbito '{scope_raw}'. Opciones válidas: {', '.join(valid_opts)}")

    champs = [c for c in grg.CHAMPIONSHIPS if c["modalidad"] == mod_match]
    if has_1s and not has_2s:
        champs = [c for c in champs if "primer" in c["campeonato"].lower()]
    elif has_2s and not has_1s:
        champs = [c for c in champs if "segundo" in c["campeonato"].lower()]

    if len(champs) == 1:
        c = champs[0]
        sem = c["campeonato"]
        out_dir = os.path.join(INFORMES_DIR, mod_match, sem) if "semestre" in sem.lower() else os.path.join(INFORMES_DIR, mod_match)
        return (
            f"{mod_match.upper()} — {sem.upper()}",
            f"{mod_match} ({sem})",
            mod_match,
            champs,
            out_dir,
            slug_safe(f"{mod_match}_{sem}_2026"),
        )

    # Modalidad completa (Primer + Segundo Semestre consolidados)
    return (
        f"{mod_match.upper()} — TEMPORADA ANUAL 2026 (1S + 2S)",
        f"{mod_match} (1° y 2° Semestre 2026)",
        mod_match,
        champs,
        os.path.join(INFORMES_DIR, mod_match),
        slug_safe(f"{mod_match}_Anual_2026"),
    )


def resolve_brand_name(raw_brand, available_brands):
    cleaned = gia.clean_marca(raw_brand)
    fk = fold_key(cleaned or raw_brand)
    for b in available_brands:
        if fold_key(b) == fk:
            return b
    for b in available_brands:
        if fk and (fk in fold_key(b) or fold_key(b) in fk):
            return b
    return cleaned or str(raw_brand).strip()


def expand_category_tokens(raw_cats_str):
    """Separa lista de categorías soportando comas, punto y coma, y expresiones como 'CRS novatos y expertos'."""
    if not raw_cats_str:
        return []
    parts = [p.strip() for p in re.split(r"[,;|]+", str(raw_cats_str)) if p.strip()]
    expanded = []
    for p in parts:
        # Caso compuesto común: "<Prefijo> novatos y expertos" o "<Prefijo> a y b"
        m = re.match(r"^([A-Za-z0-9\-]+)\s+(novatos|expertos|novatas|expertas|a|b|600|1000)\s+y\s+(novatos|expertos|novatas|expertas|a|b|600|1000)$", p, flags=re.I)
        if m:
            expanded.append(f"{m.group(1)} {m.group(2)}")
            expanded.append(f"{m.group(1)} {m.group(3)}")
        else:
            expanded.append(p)
    return expanded


def match_requested_categories(raw_cats_str, available_cats, brand_parts_by_cat):
    if not raw_cats_str or fold_key(raw_cats_str) in ("auto", "conmarca", "marca"):
        matched = [c for c in available_cats if brand_parts_by_cat.get(c, 0) > 0]
        matched.sort(key=lambda c: (-brand_parts_by_cat.get(c, 0), c))
        return matched

    if fold_key(raw_cats_str) in ("todas", "all", "todos", "completo"):
        return list(available_cats)

    tokens = expand_category_tokens(raw_cats_str)
    avail_by_fk = {fold_key(c): c for c in available_cats}

    selected = []
    unmatched = []
    for tok in tokens:
        tk = fold_key(tok)
        # Normalización canónica de modalidad por si pasan alias como "pulsar 200 fi" o "200 expertos"
        gp_try = gia.canonical_categoria("GP Colombia", tok)
        vt_try = gia.canonical_categoria("Velotierra", tok)
        en_try = gia.canonical_categoria("Enduro", tok)

        found = None
        for cand_k in (tk, fold_key(gp_try), fold_key(vt_try), fold_key(en_try)):
            if cand_k in avail_by_fk:
                found = avail_by_fk[cand_k]
                break
        if not found:
            # Substring / token match sin ambigüedad
            subs = [c for c in available_cats if tk in fold_key(c) or fold_key(c) in tk]
            if len(subs) == 1:
                found = subs[0]
            elif len(subs) > 1:
                # Preferir coincidencia exacta de números
                nums_tok = re.findall(r"\d+", tk)
                narrowed = [c for c in subs if re.findall(r"\d+", fold_key(c)) == nums_tok]
                found = narrowed[0] if len(narrowed) == 1 else subs[0]

        if found:
            if found not in selected:
                selected.append(found)
        else:
            unmatched.append(tok)

    if unmatched:
        raise ValueError(
            f"No se encontraron las categorías {unmatched}. Categorías disponibles en este ámbito: {', '.join(available_cats)}"
        )
    return selected


def short_valida_name(champ, v_idx, v_label, multi_champ):
    rom = ROMAN_NUMS[v_idx] if v_idx < len(ROMAN_NUMS) else str(v_idx + 1)
    ciudad, _depto = gia.VENUE_META.get(v_label, ("", ""))
    tail = v_label.split(" - ")[-1].strip() if " - " in v_label else (ciudad or v_label)
    sem_prefix = ""
    if multi_champ:
        sem_prefix = "1S-" if "primer" in champ["campeonato"].lower() else ("2S-" if "segundo" in champ["campeonato"].lower() else "")
    code = f"{sem_prefix}{rom}"
    return code, f"{code} · {tail}"


def collect_universal_dataset(champs, modalidad_principal):
    """
    Extrae participaciones, sesiones (Clasificatoria, Carreras, Final), podios, récords de vuelta
    y tablas generales para cualquier lista de campeonatos de una modalidad.
    """
    global_meta = gia.build_global_rider_metadata()
    multi_champ = len(champs) > 1

    # 1. Pre-escaneo de CSVs del ámbito para perfil específico por (categoría, piloto) y global de la modalidad
    cat_rider_meta = defaultdict(lambda: defaultdict(lambda: {"motos": [], "liga": "", "club": "", "nombre": ""}))
    mod_rider_meta = defaultdict(lambda: {"liga": "", "club": "", "moto": "", "nombre": ""})
    raw_session_moto = {}  # (v_uid, cat, rk_or_num) -> clean_marca

    def norm_rider_key(modalidad, cat, num, nom):
        nom_s = " ".join(str(nom or "").strip().split())
        if modalidad == "GP Colombia" and cat == "Pulsar NS 200 FI":
            nk0 = grg.normalize_rider_name(nom_s)
            if nk0 in grg.PULSAR_VITRIX_NAME_ALIASES:
                nom_s = grg.PULSAR_VITRIX_NAME_ALIASES[nk0]
        elif modalidad == "GP Colombia" and cat == "Escuela Fedemoto":
            nk0 = grg.normalize_rider_name(nom_s)
            if nk0 in grg.ESCUELA_GP_NAME_ALIASES:
                canon = grg.ESCUELA_GP_NAME_ALIASES[nk0]
                if canon in global_meta and global_meta[canon].get("nombre"):
                    nom_s = global_meta[canon]["nombre"]
        nk = grg.normalize_rider_name(nom_s)
        return nk or f"num_{str(num).strip()}", nom_s

    for champ in champs:
        mod = champ["modalidad"]
        for v_idx, v in enumerate(champ["validas"]):
            v_uid = f"{champ['id']}__{v_idx}"
            fdir = v["files_dir"]
            if not os.path.isdir(fdir):
                continue
            for fn in sorted(os.listdir(fdir)):
                if not fn.lower().endswith(".csv"):
                    continue
                base = fn[:-4]
                cat_raw, _tipo = grg.parse_filename(base)
                cat = gia.canonical_categoria(mod, cat_raw)
                if gia.is_excluded_non_category(mod, cat):
                    continue
                with open(os.path.join(fdir, fn), "r", encoding="utf-8-sig", errors="ignore") as fp:
                    lines = fp.read().splitlines()
                if not lines:
                    continue
                delim = grg.csv_delimiter_from_first_line(lines[0])
                rows = list(csv.reader(lines, delimiter=delim))
                if not rows:
                    continue
                idx = grg.find_indexes(rows[0])
                for r in rows[1:]:
                    num = str(r[idx["numero"]]).strip() if idx["numero"] is not None and idx["numero"] < len(r) else ""
                    nom = str(r[idx["nombre"]]).strip() if idx["nombre"] is not None and idx["nombre"] < len(r) else ""
                    if not num and not nom:
                        continue
                    liga = gia.clean_liga(r[idx["liga"]]) if idx["liga"] is not None and idx["liga"] < len(r) else ""
                    club = gia.clean_club(r[idx["club"]]) if idx["club"] is not None and idx["club"] < len(r) else ""
                    moto = gia.clean_marca(r[idx["moto"]]) if idx["moto"] is not None and idx["moto"] < len(r) else ""
                    rk, clean_nom = norm_rider_key(mod, cat, num, nom)
                    mm_rec = mod_rider_meta[rk]
                    if len(clean_nom) > len(mm_rec["nombre"]):
                        mm_rec["nombre"] = clean_nom
                    if liga and not mm_rec["liga"]:
                        mm_rec["liga"] = liga
                    if club and not mm_rec["club"]:
                        mm_rec["club"] = club
                    if moto and not mm_rec["moto"]:
                        mm_rec["moto"] = moto

                    cm = cat_rider_meta[cat][rk]
                    if len(clean_nom) > len(cm["nombre"]):
                        cm["nombre"] = clean_nom
                    if liga and not cm["liga"]:
                        cm["liga"] = liga
                    if club and not cm["club"]:
                        cm["club"] = club
                    if moto:
                        cm["motos"].append((v_uid, moto))
                        raw_session_moto[(v_uid, cat, rk)] = moto
                        if num:
                            raw_session_moto[(v_uid, cat, f"num_{num}")] = moto

    def default_monomarca(cat):
        cl = cat.lower()
        if "pulsar" in cl:
            return "Bajaj"
        if "yamaha r15" in cl:
            return "Yamaha"
        if "suzuki" in cl:
            return "Suzuki"
        if "escuela fedemoto" in cl:
            return "YCF"
        return ""

    def resolve_rider(mod, v_uid, cat, num, nom, row_liga="", row_club="", row_moto=""):
        rk, clean_nom = norm_rider_key(mod, cat, num, nom)
        cm = cat_rider_meta[cat].get(rk, {})
        mm_rec = mod_rider_meta.get(rk, {})
        gl = global_meta.get(rk, {})

        best_nom = clean_person_name(cm.get("nombre") or mm_rec.get("nombre") or gl.get("nombre") or clean_nom or f"Piloto #{num}")
        best_liga = gia.clean_liga(row_liga) or cm.get("liga") or mm_rec.get("liga") or gl.get("liga") or ""
        best_club = gia.clean_club(row_club) or cm.get("club") or mm_rec.get("club") or gl.get("club") or ""

        mono = default_monomarca(cat)
        if mono and mod == "GP Colombia" and cat == "Pulsar NS 200 FI":
            best_moto = mono
        else:
            m = raw_session_moto.get((v_uid, cat, rk)) or raw_session_moto.get((v_uid, cat, f"num_{num}"))
            if not m and row_moto:
                m = gia.clean_marca(row_moto)
            if not m and cm.get("motos"):
                m = Counter(x[1] for x in cm["motos"]).most_common(1)[0][0]
            if not m:
                m = mono or mm_rec.get("moto") or gl.get("moto") or "Sin Registro"
            best_moto = m

        return rk, best_nom, best_liga, best_club, best_moto

    # 2. Extraer sesiones por válida y categoría
    categories_validas = defaultdict(list)
    all_scope_participations = []
    valida_sequence = []

    for champ in champs:
        mod = champ["modalidad"]
        exclude_nums = set(str(n).strip() for n in champ.get("exclude_pilotos_recalcular", []))

        for v_idx, v in enumerate(champ["validas"]):
            v_uid = f"{champ['id']}__{v_idx}"
            v_code, v_short = short_valida_name(champ, v_idx, v["label"], multi_champ)
            ciudad, depto = gia.VENUE_META.get(v["label"], (v["label"], ""))
            fdir = v["files_dir"]

            if champ.get("gp_colombia"):
                fl = fdir.lower()
                gp_mod = gp3 if "irc" in fl else (gp2 if "bmw" in fl else gp1)
                escenario = "Largo (2.725 m)" if ("vitrix" in fl or "irc" in fl) else "Corto-Medio"
                cats_raw_map = gp_mod.load_categorias_data()

                fem_exp_nums = set()
                for _t, _, h_f, r_f, _ in cats_raw_map.get("Femenina Expertas", []):
                    ix_f = grg.find_indexes(h_f)
                    if ix_f["numero"] is not None:
                        for rf in r_f:
                            if len(rf) > ix_f["numero"] and str(rf[ix_f["numero"]]).strip():
                                fem_exp_nums.add(str(rf[ix_f["numero"]]).strip().upper())

                by_cat_sessions = defaultdict(list)
                for rcat, items in cats_raw_map.items():
                    if rcat == "Femenina":
                        for tipo, _, h_f, r_f, _ in items:
                            ix_f = grg.find_indexes(h_f)
                            if ix_f["numero"] is None:
                                continue
                            er, nr = [], []
                            for rf in r_f:
                                if len(rf) > ix_f["numero"] and str(rf[ix_f["numero"]]).strip():
                                    (er if str(rf[ix_f["numero"]]).strip().upper() in fem_exp_nums else nr).append(rf)
                            if er:
                                by_cat_sessions["Femenina Expertas"].append((tipo, h_f, er))
                            if nr:
                                by_cat_sessions["Femenina Novatas"].append((tipo, h_f, nr))
                        continue
                    cat = gia.canonical_categoria(mod, rcat)
                    if not gia.is_excluded_non_category(mod, cat):
                        for tipo, _, h_s, r_s, _ in items:
                            by_cat_sessions[cat].append((tipo, h_s, r_s))
            else:
                escenario = f"{ciudad}, {depto}" if depto else ciudad
                by_cat_sessions = defaultdict(list)
                if os.path.isdir(fdir):
                    for fn in sorted(os.listdir(fdir)):
                        if not fn.lower().endswith(".csv"):
                            continue
                        base = fn[:-4]
                        if not base.lower().endswith(" - resultados"):
                            continue
                        cat_raw, tipo = grg.parse_filename(base)
                        cat = gia.canonical_categoria(mod, cat_raw)
                        if gia.is_excluded_non_category(mod, cat):
                            continue
                        with open(os.path.join(fdir, fn), "r", encoding="utf-8-sig", errors="ignore") as fp:
                            lines = fp.read().splitlines()
                        if not lines:
                            continue
                        delim = grg.csv_delimiter_from_first_line(lines[0])
                        rows = list(csv.reader(lines, delimiter=delim))
                        if not rows:
                            continue
                        headers = rows[0]
                        body = [
                            r for r in rows[1:]
                            if r and any(str(c).strip() for c in r)
                        ]
                        by_cat_sessions[cat].append((tipo, headers, body))

            valida_sequence.append({
                "v_uid": v_uid,
                "v_code": v_code,
                "v_short": v_short,
                "v_label": v["label"],
                "escenario": escenario,
                "champ_id": champ["id"],
            })

            for cat, sessions in by_cat_sessions.items():
                qual_sessions = []
                race_sessions = []
                final_sessions = []

                for tipo, hs, rs in sessions:
                    tl = gia.strip_accents(tipo).lower()
                    if "clasif" in tl or "practica" in tl:
                        qual_sessions.append((tipo, hs, rs))
                    elif "final" in tl:
                        final_sessions.append((tipo, hs, rs))
                    elif "carrera" in tl or "valida" in tl:
                        race_sessions.append((tipo, hs, rs))
                    else:
                        race_sessions.append((tipo, hs, rs))

                # Si no hubo sesión de carrera separada pero sí Final (algunas válidas exportan solo Final)
                effective_races = race_sessions if race_sessions else final_sessions

                seen_riders = {}
                pole_info = None
                best_qual_lap = None

                # Elegir clasificatoria principal (priorizar "clasificación final" si existe)
                qual_sorted = sorted(qual_sessions, key=lambda x: (0 if "final" in x[0].lower() else 1, x[0]))
                for q_i, (_qt, qh, qr) in enumerate(qual_sorted):
                    qidx = grg.find_indexes(qh)
                    q_tm_idx = next((i for i, h in enumerate(qh) if "mejor" in h.lower()), -1)
                    for r in qr:
                        if qidx["numero"] is None or len(r) <= qidx["numero"]:
                            continue
                        num = str(r[qidx["numero"]]).strip()
                        if not num or num in exclude_nums or "SECRETARIA" in str(r[qidx["nombre"]] if qidx["nombre"] is not None and qidx["nombre"] < len(r) else "").upper():
                            continue
                        nom = str(r[qidx["nombre"]]).strip() if qidx["nombre"] is not None and qidx["nombre"] < len(r) else ""
                        rl = r[qidx["liga"]] if qidx["liga"] is not None and qidx["liga"] < len(r) else ""
                        rc = r[qidx["club"]] if qidx["club"] is not None and qidx["club"] < len(r) else ""
                        rm = r[qidx["moto"]] if qidx["moto"] is not None and qidx["moto"] < len(r) else ""
                        rk, bnom, bliga, bclub, bmoto = resolve_rider(mod, v_uid, cat, num, nom, rl, rc, rm)

                        seen_riders.setdefault(rk, {
                            "rk": rk, "numero": num, "nombre": bnom, "liga": bliga, "club": bclub, "moto": bmoto,
                            "es_evento": num.upper().endswith("-E"), "in_qual": True, "in_race": False,
                        })
                        pos_s = str(r[qidx["pos"]]).strip() if qidx["pos"] is not None and qidx["pos"] < len(r) else ""
                        tm_s = str(r[q_tm_idx]).strip() if 0 <= q_tm_idx < len(r) else ""
                        if q_i == 0 and pos_s == "1" and pole_info is None:
                            pole_info = {"numero": num, "nombre": bnom, "moto": bmoto, "liga": bliga, "tiempo": tm_s}
                        sec = time_to_sec(tm_s)
                        if sec and (best_qual_lap is None or sec < best_qual_lap["sec"]):
                            best_qual_lap = {"numero": num, "nombre": bnom, "moto": bmoto, "tiempo": tm_s, "sec": sec}

                # Procesar mangas/carreras para largadas, finalizados y vuelta rápida
                race_starts = race_finished = 0
                starts_by_brand = Counter()
                fin_by_brand = Counter()
                best_race_lap = None

                ref_pace_sec = best_qual_lap["sec"] if best_qual_lap else None
                for _rt, rh, rr in effective_races:
                    ridx = grg.find_indexes(rh)
                    r_tm_idx = next((i for i, h in enumerate(rh) if "mejor" in h.lower()), -1)
                    for r0 in rr:
                        if ridx["pos"] is not None and ridx["pos"] < len(r0) and str(r0[ridx["pos"]]).strip() == "1":
                            ws = time_to_sec(r0[r_tm_idx]) if 0 <= r_tm_idx < len(r0) else None
                            if ws and (ref_pace_sec is None or ws < ref_pace_sec):
                                ref_pace_sec = ws
                            break

                    for r in rr:
                        if ridx["numero"] is None or len(r) <= ridx["numero"]:
                            continue
                        num = str(r[ridx["numero"]]).strip()
                        nom = str(r[ridx["nombre"]]).strip() if ridx["nombre"] is not None and ridx["nombre"] < len(r) else ""
                        if not num or num in exclude_nums or "SECRETARIA" in nom.upper() or (num == "518" and not nom):
                            continue
                        rl = r[ridx["liga"]] if ridx["liga"] is not None and ridx["liga"] < len(r) else ""
                        rc = r[ridx["club"]] if ridx["club"] is not None and ridx["club"] < len(r) else ""
                        rm = r[ridx["moto"]] if ridx["moto"] is not None and ridx["moto"] < len(r) else ""
                        rk, bnom, bliga, bclub, bmoto = resolve_rider(mod, v_uid, cat, num, nom, rl, rc, rm)

                        pos_s = str(r[ridx["pos"]]).strip().upper() if ridx["pos"] is not None and ridx["pos"] < len(r) else ""
                        is_fin = bool(re.match(r"^\d+$", pos_s))
                        race_starts += 1
                        starts_by_brand[bmoto] += 1
                        if is_fin:
                            race_finished += 1
                            fin_by_brand[bmoto] += 1

                        ent = seen_riders.setdefault(rk, {
                            "rk": rk, "numero": num, "nombre": bnom, "liga": bliga, "club": bclub, "moto": bmoto,
                            "es_evento": num.upper().endswith("-E"), "in_qual": False, "in_race": True,
                        })
                        ent["in_race"] = True
                        if bliga and not ent["liga"]:
                            ent["liga"] = bliga
                        if bclub and not ent["club"]:
                            ent["club"] = bclub
                        if bmoto and ent["moto"] in ("", "Sin Registro"):
                            ent["moto"] = bmoto

                        tm_s = str(r[r_tm_idx]).strip() if 0 <= r_tm_idx < len(r) else ""
                        sec = time_to_sec(tm_s)
                        valid_lap = is_fin and sec is not None and (ref_pace_sec is None or sec >= ref_pace_sec - 3.0)
                        if valid_lap and (best_race_lap is None or sec < best_race_lap["sec"]):
                            best_race_lap = {"numero": num, "nombre": bnom, "moto": bmoto, "tiempo": tm_s, "sec": sec}

                # Determinar el podio oficial de la válida (Final > Carrera principal > suma de mangas)
                podium_source = final_sessions[0] if final_sessions else (effective_races[-1] if effective_races else None)
                race_podium = []
                gap_1_2 = ""

                if mod == "Motocross" and fold_key(cat) == "inicio" and not final_sessions and os.path.isdir(fdir):
                    # Sumatoria especial Q + R1 + R2 para Inicio MX sin hoja Final
                    cat_files = [
                        (grg.parse_filename(fn[:-4])[1], os.path.join(fdir, fn))
                        for fn in os.listdir(fdir)
                        if fn.lower().endswith(".csv") and gia.canonical_categoria(mod, grg.parse_filename(fn[:-4])[0]) == cat
                    ]
                    agg_rows = sorted(grg.aggregate_mx_inicio_from_sessions(cat_files), key=lambda x: -x["puntos"])
                    for p_i, ar in enumerate(agg_rows[:3], 1):
                        _rk, bnom, bliga, bclub, bmoto = resolve_rider(mod, v_uid, cat, ar["numero"], ar["nombre"], ar["liga"], ar["club"], ar["moto"])
                        race_podium.append({
                            "pos": p_i, "numero": ar["numero"], "nombre": bnom, "liga": bliga or "—",
                            "club": bclub or "—", "moto": bmoto, "puntos": ar["puntos"],
                            "mejor_tm": "—", "dif": f"{fmt_pts(ar['puntos'])} pts",
                        })
                elif podium_source:
                    _pt, ph, pr = podium_source
                    pidx = grg.find_indexes(ph)
                    p_tm_idx = next((i for i, h in enumerate(ph) if "mejor" in h.lower()), -1)
                    p_dif_idx = next((i for i, h in enumerate(ph) if "dif" in h.lower() and "1" in h.lower()), -1)

                    valid_fin_rows = []
                    for r in pr:
                        if pidx["numero"] is None or len(r) <= pidx["numero"]:
                            continue
                        num = str(r[pidx["numero"]]).strip()
                        if not num or num in exclude_nums:
                            continue
                        pos_int = grg.parse_position_int(r[pidx["pos"]]) if pidx["pos"] is not None and pidx["pos"] < len(r) else 0
                        if pos_int > 0:
                            valid_fin_rows.append((pos_int, r))
                    valid_fin_rows.sort(key=lambda x: x[0])

                    for new_pos, (_orig_pos, r) in enumerate(valid_fin_rows[:3], 1):
                        num = str(r[pidx["numero"]]).strip()
                        nom = str(r[pidx["nombre"]]).strip() if pidx["nombre"] is not None and pidx["nombre"] < len(r) else ""
                        rl = r[pidx["liga"]] if pidx["liga"] is not None and pidx["liga"] < len(r) else ""
                        rc = r[pidx["club"]] if pidx["club"] is not None and pidx["club"] < len(r) else ""
                        rm = r[pidx["moto"]] if pidx["moto"] is not None and pidx["moto"] < len(r) else ""
                        _rk, bnom, bliga, bclub, bmoto = resolve_rider(mod, v_uid, cat, num, nom, rl, rc, rm)

                        pts_v = grg.row_points_from_indexes(r, pidx)
                        tm_s = str(r[p_tm_idx]).strip() if 0 <= p_tm_idx < len(r) else ""
                        dif_s = str(r[p_dif_idx]).strip() if 0 <= p_dif_idx < len(r) else ""
                        if new_pos == 2 and dif_s:
                            gap_1_2 = dif_s

                        dif_disp = "Ganador" if new_pos == 1 else (
                            f"+{dif_s} s" if (dif_s and "vuelta" not in dif_s.lower() and ":" not in dif_s) else (dif_s or (f"{fmt_pts(pts_v)} pts" if pts_v is not None else "—"))
                        )
                        race_podium.append({
                            "pos": new_pos, "numero": num, "nombre": bnom, "liga": bliga or "—",
                            "club": bclub or "—", "moto": bmoto, "puntos": pts_v or 0.0,
                            "mejor_tm": tm_s or "—", "dif": dif_disp,
                        })

                # Registrar también pilotos que solo estaban en Final (si Final tenía algún piloto extra)
                for _ft, fh, fr in final_sessions:
                    fidx = grg.find_indexes(fh)
                    for r in fr:
                        if fidx["numero"] is None or len(r) <= fidx["numero"]:
                            continue
                        num = str(r[fidx["numero"]]).strip()
                        nom = str(r[fidx["nombre"]]).strip() if fidx["nombre"] is not None and fidx["nombre"] < len(r) else ""
                        if not num or num in exclude_nums or "SECRETARIA" in nom.upper():
                            continue
                        rl = r[fidx["liga"]] if fidx["liga"] is not None and fidx["liga"] < len(r) else ""
                        rc = r[fidx["club"]] if fidx["club"] is not None and fidx["club"] < len(r) else ""
                        rm = r[fidx["moto"]] if fidx["moto"] is not None and fidx["moto"] < len(r) else ""
                        rk, bnom, bliga, bclub, bmoto = resolve_rider(mod, v_uid, cat, num, nom, rl, rc, rm)
                        seen_riders.setdefault(rk, {
                            "rk": rk, "numero": num, "nombre": bnom, "liga": bliga, "club": bclub, "moto": bmoto,
                            "es_evento": num.upper().endswith("-E"), "in_qual": False, "in_race": True,
                        })

                for x in seen_riders.values():
                    all_scope_participations.append({
                        **x,
                        "v_uid": v_uid,
                        "valida": v_code,
                        "valida_label": v["label"],
                        "champ_id": champ["id"],
                        "categoria": cat,
                    })

                categories_validas[cat].append({
                    "v_uid": v_uid,
                    "valida": v_code,
                    "valida_short": v_short,
                    "valida_label": v["label"],
                    "escenario": escenario,
                    "inscritos_totales": len(seen_riders),
                    "grilla_carrera": race_starts,
                    "finalizados": race_finished,
                    "marcas_inscritos": Counter(x["moto"] for x in seen_riders.values()),
                    "starts_by_brand": starts_by_brand,
                    "fin_by_brand": fin_by_brand,
                    "pole": pole_info,
                    "mejor_vuelta_carrera": best_race_lap,
                    "gap_1_2": gap_1_2,
                    "podio": race_podium,
                })

    # 3. Construir tablas generales acumuladas por campeonato
    standings_by_champ_cat = defaultdict(list)  # cat -> list of {"champ_label", "finalizado", "has_bonus", "v_headers", "rows"}
    for champ in champs:
        mod = champ["modalidad"]
        raw_table = grg.build_general_table(champ)
        has_bonus = bool(champ.get("final_valida_bonus", 0) >= 8)
        for cat_raw, rows in raw_table.items():
            cat = gia.canonical_categoria(mod, cat_raw)
            if gia.is_excluded_non_category(mod, cat) or not rows:
                continue
            n_val = len(rows[0]["por_valida"]) if rows else len(champ["validas"])
            v_headers = [ROMAN_NUMS[i] if i < len(ROMAN_NUMS) else str(i + 1) for i in range(n_val)]
            enriched = []
            for pos_i, r in enumerate(rows, 1):
                _rk, bnom, bliga, bclub, bmoto = resolve_rider(
                    mod, "GEN", cat, r["numero"], r["nombre"], r.get("liga", ""), r.get("club", ""), r.get("moto", "")
                )
                # Respetar marca oficial consolidada en tabla general si existe
                gen_moto = gia.clean_marca(r.get("moto")) or bmoto
                enriched.append({
                    "pos": pos_i,
                    "numero": r["numero"],
                    "nombre": bnom,
                    "liga": bliga or "—",
                    "club": bclub or "—",
                    "moto": gen_moto,
                    "por_valida": r["por_valida"],
                    "bono": r.get("bonificacion_asistencia"),
                    "total": r["total"],
                })
            standings_by_champ_cat[cat].append({
                "champ_id": champ["id"],
                "champ_label": f"{champ['modalidad']} — {champ['campeonato']}",
                "semestre": champ["campeonato"],
                "finalizado": has_bonus,
                "has_bonus": has_bonus,
                "v_headers": v_headers,
                "rows": enriched,
            })

    available_cats = sorted(
        categories_validas.keys(),
        key=lambda c: grg.categoria_sort_key(modalidad_principal, c),
    )

    return {
        "all_scope_participations": all_scope_participations,
        "categories_validas": categories_validas,
        "standings_by_champ_cat": standings_by_champ_cat,
        "available_cats": available_cats,
        "valida_sequence": valida_sequence,
        "multi_champ": multi_champ,
    }


def make_chart_image(fig, width_mm, height_mm):
    buf = io.BytesIO()
    fig.savefig(buf, format="png", dpi=260, bbox_inches="tight", facecolor="white")
    plt.close(fig)
    buf.seek(0)
    return Image(buf, width=width_mm * mm, height=height_mm * mm)


def build_chart_brand_and_evolution(brand, target_cats, parts, valida_sequence):
    plt.rcParams["font.sans-serif"] = ["Segoe UI", "Calibri", "Arial", "DejaVu Sans"]
    n_cats = min(len(target_cats), 10)
    sorted_cats = sorted(
        target_cats,
        key=lambda c: (-sum(1 for p in parts if p["categoria"] == c and p["moto"] == brand), -sum(1 for p in parts if p["categoria"] == c)),
    )[:n_cats]

    fig_h = max(3.4, min(4.3, 2.2 + 0.28 * len(sorted_cats)))
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, fig_h), gridspec_kw={"width_ratios": [1.22, 1.0]})
    fig.patch.set_facecolor("white")

    b_vals, o_vals = [], []
    for c in sorted_cats:
        cp = [p for p in parts if p["categoria"] == c]
        b = sum(1 for p in cp if p["moto"] == brand)
        b_vals.append(b)
        o_vals.append(len(cp) - b)

    y = np.arange(len(sorted_cats))
    ax1.barh(y, b_vals, height=0.58, color="#123E92", label=f"Motos {brand}")
    ax1.barh(y, o_vals, left=b_vals, height=0.58, color="#CBD5E1", label="Otras marcas / S.R.")
    ax1.set_yticks(y)
    ax1.set_yticklabels([c[:26] for c in sorted_cats], fontsize=8.2, fontweight="bold", color="#0F172A")
    ax1.invert_yaxis()
    ax1.set_xlabel("Participaciones acumuladas", fontsize=8.0, color="#334155")
    ax1.set_title(f"Presencia {brand} por Categoría", fontsize=9.8, fontweight="bold", color="#123E92", pad=8)
    max_x = max((b + o for b, o in zip(b_vals, o_vals)), default=1)
    ax1.set_xlim(0, max_x * 1.28)
    ax1.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)
    ax1.legend(loc="lower right", fontsize=7.4, frameon=True, facecolor="white", edgecolor="#E2E8F0")

    for i, (b, o) in enumerate(zip(b_vals, o_vals)):
        tot = b + o
        pct = b / tot * 100 if tot else 0
        ax1.text(tot + max_x * 0.02, i, f"{b}/{tot} ({pct:.1f}%)", va="center", fontsize=7.6, fontweight="bold", color="#123E92")

    v_labels = []
    vb_vals, vo_vals = [], []
    for vs in valida_sequence:
        vp = [p for p in parts if p["v_uid"] == vs["v_uid"]]
        if not vp:
            continue
        vb = sum(1 for p in vp if p["moto"] == brand)
        v_labels.append(vs["v_code"])
        vb_vals.append(vb)
        vo_vals.append(len(vp) - vb)

    x = np.arange(len(v_labels))
    w = min(0.52, 2.2 / max(len(v_labels), 1))
    ax2.bar(x, vb_vals, width=w, color="#123E92", label=brand)
    ax2.bar(x, vo_vals, bottom=vb_vals, width=w, color="#F7C31D", label="Otras marcas")
    ax2.set_xticks(x)
    ax2.set_xticklabels(v_labels, fontsize=8.0, fontweight="bold", color="#0F172A")
    ax2.set_ylabel("Participaciones", fontsize=8.0, color="#334155")
    ax2.set_title("Evolución por Válida (Categorías Evaluadas)", fontsize=9.8, fontweight="bold", color="#123E92", pad=8)
    max_v = max((b + o for b, o in zip(vb_vals, vo_vals)), default=1)
    ax2.set_ylim(0, max_v * 1.25)
    ax2.grid(axis="y", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)
    ax2.legend(loc="upper right", fontsize=7.4, frameon=True, facecolor="white", edgecolor="#E2E8F0")

    for i, (b, o) in enumerate(zip(vb_vals, vo_vals)):
        tot = b + o
        pct = b / tot * 100 if tot else 0
        lbl = f"{tot}\n({pct:.0f}%)" if len(v_labels) >= 5 else f"{tot} tot.\n({pct:.1f}% {brand})"
        ax2.text(i, tot + max_v * 0.02, lbl, ha="center", va="bottom", fontsize=7.1, fontweight="bold", color="#0B2861")

    fig.tight_layout(pad=1.1)
    return make_chart_image(fig, 182, 58)


def build_chart_territorial(brand, parts):
    liga_all = defaultdict(set)
    liga_b = defaultdict(set)
    club_all = defaultdict(set)
    club_b = defaultdict(set)

    for p in parts:
        if p["liga"]:
            liga_all[p["liga"]].add(p["rk"])
            if p["moto"] == brand:
                liga_b[p["liga"]].add(p["rk"])
        if p["club"]:
            club_all[p["club"]].add(p["rk"])
            if p["moto"] == brand:
                club_b[p["club"]].add(p["rk"])

    top_ligas = sorted(liga_all.items(), key=lambda x: (-len(liga_b[x[0]]), -len(x[1]), x[0]))[:10]
    top_clubs = sorted(club_all.items(), key=lambda x: (-len(club_b[x[0]]), -len(x[1]), x[0]))[:8]

    plt.rcParams["font.sans-serif"] = ["Segoe UI", "Calibri", "Arial", "DejaVu Sans"]
    fig, (ax1, ax2) = plt.subplots(1, 2, figsize=(10.6, 3.4), gridspec_kw={"width_ratios": [1.0, 1.15]})
    fig.patch.set_facecolor("white")

    if top_ligas:
        l_names = [k for k, _ in top_ligas]
        lb = [len(liga_b[k]) for k, _ in top_ligas]
        lo = [len(v) - len(liga_b[k]) for k, v in top_ligas]
        y1 = np.arange(len(l_names))
        ax1.barh(y1, lb, height=0.58, color="#123E92", label=f"Pilotos {brand}")
        ax1.barh(y1, lo, left=lb, height=0.58, color="#CBD5E1", label="Otras marcas")
        ax1.set_yticks(y1)
        ax1.set_yticklabels(l_names, fontsize=8.0, fontweight="bold", color="#0F172A")
        ax1.invert_yaxis()
        mx1 = max((b + o for b, o in zip(lb, lo)), default=1)
        ax1.set_xlim(0, mx1 * 1.25)
        for i, (b, o) in enumerate(zip(lb, lo)):
            ax1.text(b + o + mx1 * 0.02, i, f"{b}/{b+o}", va="center", fontsize=7.5, fontweight="bold", color="#123E92")
        ax1.legend(loc="lower right", fontsize=7.2, frameon=True, facecolor="white", edgecolor="#E2E8F0")
    ax1.set_title("Ligas Departamentales (Pilotos Únicos)", fontsize=9.3, fontweight="bold", color="#123E92", pad=6)
    ax1.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax1.spines["top"].set_visible(False)
    ax1.spines["right"].set_visible(False)

    if top_clubs:
        c_names = [k[:26] + ("…" if len(k) > 26 else "") for k, _ in top_clubs]
        cb = [len(club_b[k]) for k, _ in top_clubs]
        co = [len(v) - len(club_b[k]) for k, v in top_clubs]
        y2 = np.arange(len(c_names))
        ax2.barh(y2, cb, height=0.58, color="#0056B3", label=f"Pilotos {brand}")
        ax2.barh(y2, co, left=cb, height=0.58, color="#E2E8F0", label="Otras marcas")
        ax2.set_yticks(y2)
        ax2.set_yticklabels(c_names, fontsize=7.8, fontweight="bold", color="#0F172A")
        ax2.invert_yaxis()
        mx2 = max((b + o for b, o in zip(cb, co)), default=1)
        ax2.set_xlim(0, mx2 * 1.28)
        for i, (b, o) in enumerate(zip(cb, co)):
            ax2.text(b + o + mx2 * 0.02, i, f"{b} {brand} ({b+o})", va="center", fontsize=7.4, fontweight="bold", color="#0056B3")
        ax2.legend(loc="lower right", fontsize=7.2, frameon=True, facecolor="white", edgecolor="#E2E8F0")
    ax2.set_title(f"Clubes con Mayor Flota {brand}", fontsize=9.3, fontweight="bold", color="#123E92", pad=6)
    ax2.grid(axis="x", linestyle="--", alpha=0.35, color="#94A3B8")
    ax2.spines["top"].set_visible(False)
    ax2.spines["right"].set_visible(False)

    fig.tight_layout(pad=1.1)
    return make_chart_image(fig, 182, 52)


def get_styles():
    return {
        "h2_sub": ParagraphStyle("h2_sub", fontName=FONT_BOLD, fontSize=9.6, leading=11.8, textColor=C_NAVY_DARK, spaceBefore=2.0 * mm, spaceAfter=1.1 * mm),
        "body": ParagraphStyle("body", fontName=FONT_REG, fontSize=8.4, leading=11.5, textColor=C_SLATE_700, alignment=TA_JUSTIFY, spaceAfter=1.6 * mm),
        "bullet": ParagraphStyle("bullet", fontName=FONT_REG, fontSize=8.2, leading=11.2, textColor=C_SLATE_700, leftIndent=3.5 * mm, spaceAfter=1.1 * mm),
        "note": ParagraphStyle("note", fontName=FONT_ITAL, fontSize=7.3, leading=9.5, textColor=C_SLATE_500, spaceBefore=0.9 * mm, spaceAfter=1.2 * mm),
        "th": ParagraphStyle("th", fontName=FONT_BOLD, fontSize=7.4, leading=9.0, textColor=C_WHITE, alignment=TA_CENTER),
        "th_l": ParagraphStyle("th_l", fontName=FONT_BOLD, fontSize=7.4, leading=9.0, textColor=C_WHITE, alignment=TA_LEFT),
        "td": ParagraphStyle("td", fontName=FONT_REG, fontSize=7.4, leading=9.1, textColor=C_SLATE_900, alignment=TA_CENTER),
        "td_b": ParagraphStyle("td_b", fontName=FONT_BOLD, fontSize=7.4, leading=9.1, textColor=C_SLATE_900, alignment=TA_CENTER),
        "td_l": ParagraphStyle("td_l", fontName=FONT_REG, fontSize=7.4, leading=9.1, textColor=C_SLATE_900, alignment=TA_LEFT),
        "td_lb": ParagraphStyle("td_lb", fontName=FONT_BOLD, fontSize=7.4, leading=9.1, textColor=C_NAVY_DARK, alignment=TA_LEFT),
        "kpi_num": ParagraphStyle("kpi_num", fontName=FONT_BOLD, fontSize=15.0, leading=17.0, textColor=C_NAVY, alignment=TA_CENTER),
        "kpi_lbl": ParagraphStyle("kpi_lbl", fontName=FONT_BOLD, fontSize=7.1, leading=8.8, textColor=C_SLATE_900, alignment=TA_CENTER),
        "kpi_sub": ParagraphStyle("kpi_sub", fontName=FONT_REG, fontSize=6.6, leading=8.2, textColor=C_SLATE_500, alignment=TA_CENTER),
    }


def section_banner(title_text, subtitle_text=""):
    st_t = ParagraphStyle("sb_t", fontName=FONT_BOLD, fontSize=10.8, leading=13.0, textColor=C_WHITE)
    st_s = ParagraphStyle("sb_s", fontName=FONT_REG, fontSize=7.8, leading=9.8, textColor=colors.HexColor("#DBEAFE"), alignment=TA_RIGHT)
    row = [[Paragraph(title_text, st_t), Paragraph(subtitle_text, st_s)]] if subtitle_text else [[Paragraph(title_text, st_t)]]
    widths = [116 * mm, 66 * mm] if subtitle_text else [182 * mm]
    tbl = Table(row, colWidths=widths)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_NAVY),
        ("LINEBELOW", (0, 0), (-1, -1), 2.2, C_GOLD),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.5 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 2.1 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.1 * mm),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return tbl


def make_kpi_grid(cards, cols=4, total_width_mm=182):
    st = get_styles()
    col_w = (total_width_mm / cols) * mm
    rows = []
    for i in range(0, len(cards), cols):
        chunk = cards[i:i + cols]
        rows.append([
            [
                Paragraph(num_txt, st["kpi_num"]),
                Spacer(1, 0.5 * mm),
                Paragraph(lbl_txt, st["kpi_lbl"]),
                Spacer(1, 0.35 * mm),
                Paragraph(sub_txt, st["kpi_sub"]),
            ]
            for num_txt, lbl_txt, sub_txt in chunk
        ])
    tbl = Table(rows, colWidths=[col_w] * cols)
    tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_SLATE_50),
        ("GRID", (0, 0), (-1, -1), 0.8, C_SLATE_200),
        ("LINEABOVE", (0, 0), (-1, 0), 2.0, C_NAVY),
        ("TOPPADDING", (0, 0), (-1, -1), 2.1 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 2.1 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.6 * mm),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
    ]))
    return tbl


def standard_table_style(num_rows, highlight_brand_rows=None, gold_top_rows=None, compact=False, ultra_compact=False):
    pad_v = 0.72 * mm if ultra_compact else (0.98 * mm if compact else 1.25 * mm)
    hdr_v = 1.35 * mm if ultra_compact else 1.65 * mm
    cmds = [
        ("BACKGROUND", (0, 0), (-1, 0), C_NAVY),
        ("TEXTCOLOR", (0, 0), (-1, 0), C_WHITE),
        ("LINEBELOW", (0, 0), (-1, 0), 1.5, C_GOLD),
        ("GRID", (0, 0), (-1, -1), 0.45, C_SLATE_200),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("TOPPADDING", (0, 0), (-1, 0), hdr_v),
        ("BOTTOMPADDING", (0, 0), (-1, 0), hdr_v),
        ("TOPPADDING", (0, 1), (-1, -1), pad_v),
        ("BOTTOMPADDING", (0, 1), (-1, -1), pad_v),
        ("LEFTPADDING", (0, 0), (-1, -1), 1.35 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 1.35 * mm),
    ]
    for r in range(1, num_rows):
        if r % 2 == 0:
            cmds.append(("BACKGROUND", (0, r), (-1, r), C_SLATE_50))
    if highlight_brand_rows:
        for r in highlight_brand_rows:
            cmds.append(("BACKGROUND", (0, r), (-1, r), C_BRAND_LIGHT))
    if gold_top_rows:
        for r in gold_top_rows:
            cmds.append(("BACKGROUND", (0, r), (-1, r), C_GOLD_SOFT))
    return TableStyle(cmds)


def generate_brand_pdf(brand_raw, scope_raw, categorias_raw=None, output_pdf=None):
    scope_title, scope_sub, mod_principal, champs, default_out_dir, file_slug = resolve_scope(scope_raw)
    ds = collect_universal_dataset(champs, mod_principal)

    all_scope_parts = ds["all_scope_participations"]
    available_brands = sorted(set(p["moto"] for p in all_scope_parts if p["moto"] and p["moto"] != "Sin Registro"))
    brand = resolve_brand_name(brand_raw, available_brands)

    brand_parts_by_cat = Counter(p["categoria"] for p in all_scope_parts if p["moto"] == brand)
    target_cats = match_requested_categories(categorias_raw, ds["available_cats"], brand_parts_by_cat)

    if not target_cats:
        raise ValueError(
            f"La marca '{brand}' no registra participaciones en '{scope_sub}'. Marcas activas en este ámbito: {', '.join(available_brands)}"
        )

    parts = [p for p in all_scope_parts if p["categoria"] in target_cats]
    tot_parts = len(parts)
    brand_parts = sum(1 for p in parts if p["moto"] == brand)
    if brand_parts == 0:
        raise ValueError(
            f"La marca '{brand}' tiene 0 participaciones en las categorías seleccionadas ({', '.join(target_cats)}). "
            f"Marcas presentes: {', '.join(sorted(Counter(p['moto'] for p in parts).keys()))}"
        )

    if not output_pdf:
        os.makedirs(default_out_dir, exist_ok=True)
        output_pdf = os.path.join(default_out_dir, f"Informe_Ejecutivo_{slug_safe(brand)}_{file_slug}.pdf")
    else:
        os.makedirs(os.path.dirname(os.path.abspath(output_pdf)), exist_ok=True)

    st = get_styles()
    known_parts = sum(1 for p in parts if p["moto"] not in ("", "Sin Registro"))

    # Identificar categorías 100% monomarca de esta marca vs multimarca abiertas
    monomarca_cats = [
        c for c in target_cats
        if len([p for p in parts if p["categoria"] == c]) > 0
        and all(p["moto"] == brand for p in parts if p["categoria"] == c)
    ]
    open_parts = [p for p in parts if p["categoria"] not in monomarca_cats]
    open_brand_parts = sum(1 for p in open_parts if p["moto"] == brand)

    u_scope_riders = set(p["rk"] for p in all_scope_parts)
    u_riders = set(p["rk"] for p in parts)
    u_brand_riders = set(p["rk"] for p in parts if p["moto"] == brand)
    event_riders = set(p["rk"] for p in parts if p["es_evento"])
    event_brand_riders = set(p["rk"] for p in parts if p["es_evento"] and p["moto"] == brand)

    rider_brand_cats = defaultdict(set)
    rider_names = {}
    rider_ligas = {}
    for p in parts:
        rider_names[p["rk"]] = p["nombre"]
        if p["liga"]:
            rider_ligas[p["rk"]] = p["liga"]
        if p["moto"] == brand:
            rider_brand_cats[p["rk"]].add(p["categoria"])
    multicat_brand = [rk for rk, cs in rider_brand_cats.items() if len(cs) >= 2]

    # Conteos deportivos
    brand_wins = brand_silvers = brand_bronzes = brand_podiums = total_races = total_podium_slots = 0
    brand_poles = total_poles = 0
    brand_fl = total_fl = 0
    tot_brand_starts = tot_brand_fin = 0

    for tc in target_cats:
        for vd in ds["categories_validas"][tc]:
            if vd["podio"]:
                total_races += 1
                total_podium_slots += len(vd["podio"])
            tot_brand_starts += vd["starts_by_brand"].get(brand, 0)
            tot_brand_fin += vd["fin_by_brand"].get(brand, 0)
            for x in vd["podio"]:
                if x["moto"] == brand:
                    brand_podiums += 1
                    if x["pos"] == 1:
                        brand_wins += 1
                    elif x["pos"] == 2:
                        brand_silvers += 1
                    elif x["pos"] == 3:
                        brand_bronzes += 1
            if vd["pole"]:
                total_poles += 1
                if vd["pole"]["moto"] == brand:
                    brand_poles += 1
            if vd["mejor_vuelta_carrera"]:
                total_fl += 1
                if vd["mejor_vuelta_carrera"]["moto"] == brand:
                    brand_fl += 1

    # Títulos / Lideratos generales en los campeonatos evaluados
    all_finalized = all(bool(c.get("final_valida_bonus", 0) >= 8) for c in champs)
    title_noun = "TÍTULOS NACIONALES" if all_finalized else "LIDERATOS GENERALES"
    champ_word = "Campeón" if all_finalized else "Líder"

    total_championship_tables = 0
    brand_titles_list = []
    brand_top10_slots = 0
    total_top10_slots = 0
    for tc in target_cats:
        for st_tbl in ds["standings_by_champ_cat"].get(tc, []):
            total_championship_tables += 1
            top10 = st_tbl["rows"][:10]
            total_top10_slots += len(top10)
            brand_top10_slots += sum(1 for r in top10 if r["moto"] == brand)
            if st_tbl["rows"] and st_tbl["rows"][0]["moto"] == brand:
                lbl_c = f"{tc} ({st_tbl['semestre']})" if ds["multi_champ"] else tc
                brand_titles_list.append(lbl_c)

    ligas_all_set = set(p["liga"] for p in parts if p["liga"])
    ligas_brand_set = set(p["liga"] for p in parts if p["liga"] and p["moto"] == brand)
    clubs_all_set = set(p["club"] for p in parts if p["club"])
    clubs_brand_set = set(p["club"] for p in parts if p["club"] and p["moto"] == brand)

    story = []

    # =========================================================================
    # PÁGINA 1: PORTADA EJECUTIVA + KPIS + TABLA SÍNTESIS + CONCLUSIONES
    # =========================================================================
    logo_cell = ""
    if os.path.isfile(LOGO_PATH):
        with PILImage.open(LOGO_PATH) as im:
            aspect = im.size[0] / float(im.size[1])
        lh = 18.5 * mm
        logo_img = Image(LOGO_PATH, width=lh * aspect, height=lh)
        logo_badge = Table([[logo_img]], colWidths=[21.5 * mm], rowHeights=[21.5 * mm])
        logo_badge.setStyle(TableStyle([
            ("BACKGROUND", (0, 0), (-1, -1), C_WHITE),
            ("ALIGN", (0, 0), (-1, -1), "CENTER"),
            ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
            ("LEFTPADDING", (0, 0), (-1, -1), 1 * mm),
            ("RIGHTPADDING", (0, 0), (-1, -1), 1 * mm),
            ("TOPPADDING", (0, 0), (-1, -1), 1 * mm),
            ("BOTTOMPADDING", (0, 0), (-1, -1), 1 * mm),
        ]))
        logo_cell = logo_badge

    st_cov_sup = ParagraphStyle("csup", fontName=FONT_BOLD, fontSize=8.2, leading=10.2, textColor=C_GOLD)
    st_cov_tit = ParagraphStyle("ctit", fontName=FONT_BOLD, fontSize=14.8, leading=17.8, textColor=C_WHITE)
    st_cov_sub = ParagraphStyle("csub", fontName=FONT_REG, fontSize=8.5, leading=11.2, textColor=colors.HexColor("#E2E8F0"))

    cats_preview = ", ".join(target_cats[:7]) + (f" (+{len(target_cats)-7} más)" if len(target_cats) > 7 else "")
    hero_right = [
        Paragraph("FEDERACIÓN COLOMBIANA DE MOTOCICLISMO · COMISIÓN DE JUZGAMIENTO", st_cov_sup),
        Spacer(1, 0.9 * mm),
        Paragraph(f"INFORME EJECUTIVO PARA LA MARCA {brand.upper()} — {scope_title}", st_cov_tit),
        Spacer(1, 1.1 * mm),
        Paragraph(
            f"Análisis integral de participaciones, cuota de parque automotor, desempeño competitivo, fiabilidad y alcance territorial en <b>{len(target_cats)} categoría(s)</b>: <i>{cats_preview}</i> ({len(ds['valida_sequence'])} válidas evaluadas).",
            st_cov_sub,
        ),
    ]
    hero_tbl = Table([[logo_cell, hero_right]], colWidths=[26 * mm, 156 * mm])
    hero_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_NAVY_DARK),
        ("LINEBELOW", (0, 0), (-1, -1), 3.0, C_GOLD),
        ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
        ("ALIGN", (0, 0), (0, 0), "CENTER"),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.5 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 4.0 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 4.0 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 4.0 * mm),
    ]))
    story.append(hero_tbl)
    story.append(Spacer(1, 2.8 * mm))

    estado_global_str = "Finalizado Oficial" if all_finalized else "En Curso"
    meta_st = ParagraphStyle("mst", fontName=FONT_REG, fontSize=7.5, leading=9.3, textColor=C_SLATE_700)
    meta_tbl = Table([[
        Paragraph(f"<b>Destinatario:</b> Marca {brand.upper()}", meta_st),
        Paragraph(f"<b>Ámbito:</b> {scope_sub} ({len(ds['valida_sequence'])} Válidas)", meta_st),
        Paragraph(f"<b>Estado:</b> {estado_global_str}", meta_st),
    ]], colWidths=[56 * mm, 76 * mm, 50 * mm])
    meta_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_SLATE_100),
        ("BOX", (0, 0), (-1, -1), 0.6, C_SLATE_200),
        ("TOPPADDING", (0, 0), (-1, -1), 1.5 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.5 * mm),
        ("LEFTPADDING", (0, 0), (-1, -1), 2.4 * mm),
    ]))
    story.append(meta_tbl)
    story.append(Spacer(1, 2.8 * mm))

    # 8 KPI Cards adaptativas
    tot_beff = (tot_brand_fin / tot_brand_starts * 100) if tot_brand_starts else 0.0
    pole_or_eff_card = (
        (f"{brand_poles} / {total_poles}", f"POLE POSITIONS ({fmt_pct(brand_poles / total_poles * 100)})", f"Clasificatorias lideradas por {brand}")
        if total_poles > 0
        else (fmt_pct(tot_beff), f"FIABILIDAD MECÁNICA {brand.upper()}", f"{tot_brand_fin} finalizados de {tot_brand_starts} largadas")
    )
    fl_or_top10_card = (
        (f"{brand_fl} / {total_fl}", f"VUELTAS RÁPIDAS ({fmt_pct(brand_fl / total_fl * 100)})", f"Récords válidos en carrera sobre {brand}")
        if total_fl > 0
        else (f"{brand_top10_slots} / {total_top10_slots}", f"CUPOS TOP 10 GENERAL", f"Presencia de {brand} en puestos de honor")
    )
    titles_sub = " · ".join(brand_titles_list[:3]) + (f" (+{len(brand_titles_list)-3})" if len(brand_titles_list) > 3 else "")
    if not titles_sub:
        titles_sub = f"{brand_top10_slots}/{total_top10_slots} cupos en Top 10 General"

    kpi_cards = [
        (f"{brand_parts} / {tot_parts}", f"PARTICIPACIONES {brand.upper()}", f"{fmt_pct(brand_parts / tot_parts * 100)} del bloque ({fmt_pct(brand_parts / known_parts * 100 if known_parts else 0)} marcas reg.)"),
        (f"{len(u_brand_riders)} / {len(u_riders)}", f"PILOTOS ÚNICOS {brand.upper()}", f"{fmt_pct(len(u_brand_riders) / len(u_riders) * 100 if u_riders else 0)} de los pilotos evaluados"),
        (fmt_pct(tot_parts / len(all_scope_parts) * 100 if all_scope_parts else 0), f"PESO EN {mod_principal.upper()}", f"{tot_parts} de {len(all_scope_parts)} participaciones del ámbito"),
        (f"{len(brand_titles_list)} de {total_championship_tables}", f"{title_noun} 2026", titles_sub),
        (f"{brand_podiums} / {total_podium_slots}", f"PODIOS DE VÁLIDA ({fmt_pct(brand_podiums / total_podium_slots * 100 if total_podium_slots else 0)})", f"{brand_wins} oros, {brand_silvers} platas y {brand_bronzes} bronces"),
        pole_or_eff_card,
        fl_or_top10_card,
        (f"{len(ligas_brand_set)} Ligas", "ALCANCE TERRITORIAL", f"Presente en {len(ligas_brand_set)}/{len(ligas_all_set)} deptos. y {len(clubs_brand_set)} clubes"),
    ]
    story.append(make_kpi_grid(kpi_cards, cols=4))
    story.append(Spacer(1, 3.0 * mm))

    # Tabla resumen de las categorías evaluadas
    story.append(Paragraph(f"1. Resumen Consolidado de Categorías Evaluadas — {scope_sub}", st["h2_sub"]))
    sum_rows = [[
        Paragraph("Categoría", st["th_l"]),
        Paragraph("Part.<br/>Tot.", st["th"]),
        Paragraph("Pilotos<br/>Únicos", st["th"]),
        Paragraph(f"Part.<br/>{brand}", st["th"]),
        Paragraph(f"Cuota<br/>{brand}", st["th"]),
        Paragraph(f"Oros<br/>{brand}", st["th"]),
        Paragraph(f"Podios<br/>{brand}", st["th"]),
        Paragraph(f"Efectiv.<br/>{brand}", st["th"]),
        Paragraph(f"{champ_word} General 2026 (Marca)", st["th_l"]),
    ]]

    compact_front = len(target_cats) > 7
    for tc in target_cats:
        cp = [p for p in parts if p["categoria"] == tc]
        cu = set(p["rk"] for p in cp)
        cb = sum(1 for p in cp if p["moto"] == brand)
        vds = ds["categories_validas"][tc]
        n_rac = sum(1 for v in vds if v["podio"])
        n_pod_slots = sum(len(v["podio"]) for v in vds)
        wins_c = sum(1 for v in vds for x in v["podio"] if x["pos"] == 1 and x["moto"] == brand)
        pods_c = sum(1 for v in vds for x in v["podio"] if x["moto"] == brand)
        bs = sum(v["starts_by_brand"].get(brand, 0) for v in vds)
        bf = sum(v["fin_by_brand"].get(brand, 0) for v in vds)
        beff_str = fmt_pct(bf / bs * 100) if bs else "—"

        st_tables = ds["standings_by_champ_cat"].get(tc, [])
        if len(st_tables) == 1 and st_tables[0]["rows"]:
            cr0 = st_tables[0]["rows"][0]
            champ_str = f"#{cr0['numero']} {cr0['nombre']} ({cr0['moto']})"
        elif len(st_tables) > 1:
            leaders = [f"{t['semestre'][:2].upper()}: {t['rows'][0]['nombre']} ({t['rows'][0]['moto']})" for t in st_tables if t["rows"]]
            champ_str = " | ".join(leaders)
        else:
            champ_str = "—"

        sum_rows.append([
            Paragraph(tc, st["td_lb"] if cb > 0 else st["td_l"]),
            Paragraph(str(len(cp)), st["td_b"]),
            Paragraph(str(len(cu)), st["td"]),
            Paragraph(str(cb), st["td_b"] if cb else st["td"]),
            Paragraph(fmt_pct(cb / len(cp) * 100 if cp else 0), st["td_b"] if cb else st["td"]),
            Paragraph(f"{wins_c}/{n_rac}", st["td"]),
            Paragraph(f"{pods_c}/{n_pod_slots}", st["td_b"] if pods_c else st["td"]),
            Paragraph(beff_str, st["td"]),
            Paragraph(champ_str, st["td_l"]),
        ])

    sum_rows.append([
        Paragraph(f"TOTAL ({len(target_cats)} CATEGORÍAS)", st["td_lb"]),
        Paragraph(str(tot_parts), st["td_b"]),
        Paragraph(str(len(u_riders)), st["td_b"]),
        Paragraph(str(brand_parts), st["td_b"]),
        Paragraph(fmt_pct(brand_parts / tot_parts * 100 if tot_parts else 0), st["td_b"]),
        Paragraph(f"{brand_wins}/{total_races}", st["td_b"]),
        Paragraph(f"{brand_podiums}/{total_podium_slots}", st["td_b"]),
        Paragraph(fmt_pct(tot_beff) if tot_brand_starts else "—", st["td_b"]),
        Paragraph(f"{len(brand_titles_list)}/{total_championship_tables} {title_noun.title()} {brand}", st["td_lb"]),
    ])

    sum_tbl = Table(
        sum_rows,
        colWidths=[31 * mm, 12 * mm, 13 * mm, 13 * mm, 15 * mm, 14 * mm, 14 * mm, 15 * mm, 55 * mm],
    )
    sum_style = standard_table_style(len(sum_rows), gold_top_rows=[len(sum_rows) - 1], compact=compact_front)
    sum_style.add("LINEABOVE", (0, len(sum_rows) - 1), (-1, len(sum_rows) - 1), 1.2, C_NAVY)
    sum_tbl.setStyle(sum_style)
    story.append(sum_tbl)
    story.append(Spacer(1, 2.8 * mm))

    # Hallazgos estratégicos dinámicos
    story.append(Paragraph(f"2. Conclusiones Estratégicas de Valor para la Marca {brand.upper()}", st["h2_sub"]))
    rival_brands_count = len(set(p["moto"] for p in parts if p["moto"] not in ("", "Sin Registro", brand)))
    sweeps_count = sum(
        1 for tc in target_cats for v in ds["categories_validas"][tc]
        if len(v["podio"]) >= 3 and all(x["moto"] == brand for x in v["podio"][:3])
    )

    bullet_1 = (
        f"<b>1. Posicionamiento en el parque automotor:</b> En el conjunto evaluado, <b>{brand}</b> registró <b>{brand_parts} de {tot_parts} participaciones ({fmt_pct(brand_parts / tot_parts * 100)})</b> con <b>{len(u_brand_riders)} pilotos únicos</b> frente a otras {rival_brands_count} marcas registradas."
    )
    if monomarca_cats and open_parts:
        bullet_1 += (
            f" Excluyendo su(s) copa(s) monomarca (<i>{', '.join(monomarca_cats)}</i>), en las categorías abiertas multimarca alcanzó <b>{open_brand_parts} de {len(open_parts)} participaciones ({fmt_pct(open_brand_parts / len(open_parts) * 100)})</b>."
        )

    bullet_2 = (
        f"<b>2. Peso estructural dentro de {mod_principal}:</b> Las categorías analizadas representan el <b>{fmt_pct(tot_parts / len(all_scope_parts) * 100 if all_scope_parts else 0)} de todas las participaciones</b> de {scope_sub} ({tot_parts} de {len(all_scope_parts)}) y reúnen al <b>{fmt_pct(len(u_riders) / len(u_scope_riders) * 100 if u_scope_riders else 0)} del padrón total de pilotos</b> ({len(u_riders)} de {len(u_scope_riders)})."
    )

    bullet_3 = (
        f"<b>3. Efectividad competitiva y protagonismo en podios:</b> Las motocicletas <b>{brand}</b> conquistaron <b>{brand_wins} victorias de válida ({fmt_pct(brand_wins / total_races * 100 if total_races else 0)})</b> y <b>{brand_podiums} podios totales ({fmt_pct(brand_podiums / total_podium_slots * 100 if total_podium_slots else 0)})</b>"
        + (f", incluyendo <b>{sweeps_count} barrida(s) completa(s) 1°-2°-3°</b>" if sweeps_count else "")
        + f", además de ocupar <b>{brand_top10_slots} de los {total_top10_slots} cupos del Top 10 General ({fmt_pct(brand_top10_slots / total_top10_slots * 100 if total_top10_slots else 0)})</b>."
    )

    bullet_4 = (
        f"<b>4. Fidelidad de plataforma y cobertura nacional:</b> <b>{brand}</b> tuvo representación activa en <b>{len(ligas_brand_set)} Ligas Departamentales</b> y <b>{len(clubs_brand_set)} Clubes Deportivos</b>, con una tasa de fiabilidad mecánica en carrera del <b>{fmt_pct(tot_beff)}</b> ({tot_brand_fin}/{tot_brand_starts} largadas finalizadas)"
        + (f" y <b>{len(multicat_brand)} pilotos</b> compitiendo en 2 o más categorías sobre {brand}." if multicat_brand else ".")
    )

    for b_txt in (bullet_1, bullet_2, bullet_3, bullet_4):
        story.append(Paragraph(f"• {b_txt}", st["bullet"]))

    story.append(PageBreak())

    # =========================================================================
    # PÁGINA 2: INTELIGENCIA DE MARCA (OEM), EVOLUCIÓN POR VÁLIDA Y FIDELIDAD
    # =========================================================================
    story.append(section_banner(
        f"INTELIGENCIA COMPETITIVA OEM — {brand.upper()} FRENTE AL MERCADO",
        "Cuota por categoría, evolución por válida y desempeño frente a rivales",
    ))
    story.append(Spacer(1, 2.2 * mm))
    story.append(build_chart_brand_and_evolution(brand, target_cats, parts, ds["valida_sequence"]))
    story.append(Spacer(1, 2.0 * mm))

    story.append(Paragraph("Comparativa Oficial de Marcas (OEM) en las Categorías Analizadas", st["h2_sub"]))
    brand_cnt = Counter(p["moto"] for p in parts)
    brand_uids_map = defaultdict(set)
    for p in parts:
        brand_uids_map[p["moto"]].add(p["rk"])

    oem_wins = Counter()
    oem_pods = Counter()
    for tc in target_cats:
        for vd in ds["categories_validas"][tc]:
            for pr in vd["podio"]:
                oem_pods[pr["moto"]] += 1
                if pr["pos"] == 1:
                    oem_wins[pr["moto"]] += 1

    oem_top10 = Counter()
    oem_titles = Counter()
    for tc in target_cats:
        for st_tbl in ds["standings_by_champ_cat"].get(tc, []):
            if st_tbl["rows"]:
                oem_titles[st_tbl["rows"][0]["moto"]] += 1
            for r in st_tbl["rows"][:10]:
                oem_top10[r["moto"]] += 1

    oem_rows = [[
        Paragraph("Marca", st["th_l"]),
        Paragraph("Participaciones", st["th"]),
        Paragraph("Cuota Global", st["th"]),
        Paragraph("Pilotos Únicos", st["th"]),
        Paragraph("Victorias Válida", st["th"]),
        Paragraph("Podios Válida", st["th"]),
        Paragraph("Cupos Top 10 Gen.", st["th"]),
        Paragraph("1° Gen.", st["th"]),
    ]]

    ordered_oem = [b for b, _ in brand_cnt.most_common() if b != "Sin Registro"]
    if brand not in ordered_oem:
        ordered_oem.insert(0, brand)
    if brand_cnt.get("Sin Registro"):
        ordered_oem.append("Sin Registro")

    # Asegurar que la marca objetivo siempre esté visible dentro de las primeras 10 filas
    top_oem = ordered_oem[:10]
    if brand not in top_oem:
        top_oem = top_oem[:9] + [brand]
    rest_oem = [b for b in ordered_oem if b not in top_oem]

    highlight_oem_rows = []
    for r_idx, b in enumerate(top_oem, 1):
        cnt = brand_cnt[b]
        is_target = (b == brand)
        if is_target:
            highlight_oem_rows.append(r_idx)
        oem_rows.append([
            Paragraph(b, st["td_lb"] if is_target else st["td_l"]),
            Paragraph(str(cnt), st["td_b"] if is_target else st["td"]),
            Paragraph(fmt_pct(cnt / tot_parts * 100 if tot_parts else 0), st["td_b"] if is_target else st["td"]),
            Paragraph(str(len(brand_uids_map[b])), st["td"]),
            Paragraph(str(oem_wins[b]), st["td_b"] if oem_wins[b] else st["td"]),
            Paragraph(str(oem_pods[b]), st["td_b"] if oem_pods[b] else st["td"]),
            Paragraph(f"{oem_top10[b]} / {total_top10_slots}", st["td_b"] if is_target else st["td"]),
            Paragraph(str(oem_titles[b]), st["td_b"] if oem_titles[b] else st["td"]),
        ])

    if rest_oem:
        rcnt = sum(brand_cnt[b] for b in rest_oem)
        ruids = set().union(*(brand_uids_map[b] for b in rest_oem))
        oem_rows.append([
            Paragraph(f"Otras ({len(rest_oem)} marcas: {', '.join(rest_oem[:6])})", st["td_l"]),
            Paragraph(str(rcnt), st["td"]),
            Paragraph(fmt_pct(rcnt / tot_parts * 100 if tot_parts else 0), st["td"]),
            Paragraph(str(len(ruids)), st["td"]),
            Paragraph(str(sum(oem_wins[b] for b in rest_oem)), st["td"]),
            Paragraph(str(sum(oem_pods[b] for b in rest_oem)), st["td"]),
            Paragraph(f"{sum(oem_top10[b] for b in rest_oem)} / {total_top10_slots}", st["td"]),
            Paragraph(str(sum(oem_titles[b] for b in rest_oem)), st["td"]),
        ])

    oem_tbl = Table(oem_rows, colWidths=[41 * mm, 24 * mm, 20 * mm, 20 * mm, 21 * mm, 19 * mm, 21 * mm, 16 * mm])
    oem_tbl.setStyle(standard_table_style(len(oem_rows), highlight_brand_rows=highlight_oem_rows, compact=True))
    story.append(oem_tbl)
    story.append(Spacer(1, 2.5 * mm))

    # Desglose por Válida
    story.append(Paragraph(f"Evolución de Participación y Rendimiento de {brand} por Válida", st["h2_sub"]))
    val_rows = [[
        Paragraph("Válida Oficial", st["th_l"]),
        Paragraph("Sede / Trazado", st["th"]),
        Paragraph("Inscr. Bloque", st["th"]),
        Paragraph(f"Motos {brand}", st["th"]),
        Paragraph(f"Cuota {brand}", st["th"]),
        Paragraph(f"Largadas {brand}", st["th"]),
        Paragraph(f"Finalizados {brand}", st["th"]),
        Paragraph(f"Podios {brand}", st["th"]),
    ]]
    for vs in ds["valida_sequence"]:
        vuid = vs["v_uid"]
        vp = [p for p in parts if p["v_uid"] == vuid]
        if not vp:
            continue
        vb = sum(1 for p in vp if p["moto"] == brand)
        bs = sum(vv["starts_by_brand"].get(brand, 0) for tc in target_cats for vv in ds["categories_validas"][tc] if vv["v_uid"] == vuid)
        bf = sum(vv["fin_by_brand"].get(brand, 0) for tc in target_cats for vv in ds["categories_validas"][tc] if vv["v_uid"] == vuid)
        bpod = sum(sum(1 for x in vv["podio"] if x["moto"] == brand) for tc in target_cats for vv in ds["categories_validas"][tc] if vv["v_uid"] == vuid)
        tot_pod_v = sum(len(vv["podio"]) for tc in target_cats for vv in ds["categories_validas"][tc] if vv["v_uid"] == vuid)
        val_rows.append([
            Paragraph(vs["v_label"], st["td_lb"]),
            Paragraph(vs["escenario"], st["td"]),
            Paragraph(str(len(vp)), st["td_b"]),
            Paragraph(str(vb), st["td_b"]),
            Paragraph(fmt_pct(vb / len(vp) * 100), st["td_b"]),
            Paragraph(str(bs), st["td"]),
            Paragraph(f"{bf} ({fmt_pct(bf / bs * 100 if bs else 0)})" if bs else "—", st["td"]),
            Paragraph(f"{bpod} / {tot_pod_v}", st["td_b"]),
        ])

    vtbl_macro = Table(val_rows, colWidths=[45 * mm, 33 * mm, 18 * mm, 18 * mm, 18 * mm, 17 * mm, 19 * mm, 14 * mm])
    vtbl_macro.setStyle(standard_table_style(len(val_rows), compact=True))
    story.append(vtbl_macro)
    story.append(Spacer(1, 2.2 * mm))

    top_multi_names = [
        f"{rider_names[rk]} ({len(cs)} cat.)"
        for rk, cs in sorted(rider_brand_cats.items(), key=lambda x: (-len(x[1]), rider_names[x[0]]))[:5]
        if len(cs) >= 2
    ]
    box_txt = (
        f"<b>Escalera Deportiva y Captación de Pilotos ({brand}):</b> Sobre un total de <b>{len(u_brand_riders)} pilotos únicos</b> que compitieron con {brand}, "
        + (
            f"<b>{len(multicat_brand)} pilotos ({fmt_pct(len(multicat_brand)/len(u_brand_riders)*100)})</b> disputaron 2 o más categorías evaluadas con la marca (destacando: {', '.join(top_multi_names)}). "
            if top_multi_names else "los pilotos mantuvieron dedicación focalizada en su categoría principal. "
        )
        + (
            f"Asimismo, de los <b>{len(event_riders)} pilotos debutantes con Licencia por Evento (-E)</b>, <b>{len(event_brand_riders)} ({fmt_pct(len(event_brand_riders)/len(event_riders)*100)})</b> ingresaron al campeonato sobre motocicletas {brand}."
            if event_riders else f"La totalidad de los inscritos compitió con licencia federada nacional."
        )
    )
    box_tbl = Table([[Paragraph(box_txt, st["body"])]], colWidths=[182 * mm])
    box_tbl.setStyle(TableStyle([
        ("BACKGROUND", (0, 0), (-1, -1), C_GOLD_SOFT),
        ("BOX", (0, 0), (-1, -1), 0.8, C_GOLD_BORDER),
        ("LEFTPADDING", (0, 0), (-1, -1), 3.0 * mm),
        ("RIGHTPADDING", (0, 0), (-1, -1), 3.0 * mm),
        ("TOPPADDING", (0, 0), (-1, -1), 2.0 * mm),
        ("BOTTOMPADDING", (0, 0), (-1, -1), 1.2 * mm),
    ]))
    story.append(box_tbl)

    story.append(PageBreak())

    # =========================================================================
    # PÁGINA 3: ALCANCE TERRITORIAL (LIGAS Y CLUBES)
    # =========================================================================
    story.append(section_banner(
        f"ALCANCE TERRITORIAL DE {brand.upper()}: LIGAS Y CLUBES DEPORTIVOS",
        "Distribución departamental y escuelas aliadas con presencia de la marca",
    ))
    story.append(Spacer(1, 2.0 * mm))
    story.append(build_chart_territorial(brand, parts))
    story.append(Spacer(1, 1.8 * mm))

    liga_u = defaultdict(set)
    liga_bu = defaultdict(set)
    liga_p = Counter()
    liga_bp = Counter()
    liga_pods_b = Counter()

    for p in parts:
        if p["liga"]:
            liga_u[p["liga"]].add(p["rk"])
            liga_p[p["liga"]] += 1
            if p["moto"] == brand:
                liga_bu[p["liga"]].add(p["rk"])
                liga_bp[p["liga"]] += 1

    for tc in target_cats:
        for vd in ds["categories_validas"][tc]:
            for pr in vd["podio"]:
                if pr["moto"] == brand and pr["liga"] and pr["liga"] != "—":
                    liga_pods_b[pr["liga"]] += 1

    story.append(Paragraph("Participación por Liga Departamental en las Categorías Evaluadas", st["h2_sub"]))
    liga_rows = [[
        Paragraph("Liga Departamental", st["th_l"]),
        Paragraph("Pilotos Únicos", st["th"]),
        Paragraph(f"Pilotos {brand}", st["th"]),
        Paragraph(f"% Adopción {brand}", st["th"]),
        Paragraph("Part. Totales", st["th"]),
        Paragraph(f"Part. {brand}", st["th"]),
        Paragraph(f"Podios {brand}", st["th"]),
    ]]
    sorted_ligas = sorted(liga_u.items(), key=lambda x: (-len(liga_bu[x[0]]), -len(x[1]), x[0]))
    max_ligas_show = 14
    for l_name, us in sorted_ligas[:max_ligas_show]:
        bu_cnt = len(liga_bu[l_name])
        u_cnt = len(us)
        liga_rows.append([
            Paragraph(l_name, st["td_lb"] if bu_cnt > 0 else st["td_l"]),
            Paragraph(str(u_cnt), st["td"]),
            Paragraph(str(bu_cnt), st["td_b"] if bu_cnt else st["td"]),
            Paragraph(fmt_pct(bu_cnt / u_cnt * 100), st["td_b"] if bu_cnt / u_cnt >= 0.5 else st["td"]),
            Paragraph(str(liga_p[l_name]), st["td"]),
            Paragraph(str(liga_bp[l_name]), st["td_b"] if liga_bp[l_name] else st["td"]),
            Paragraph(str(liga_pods_b[l_name]) if liga_pods_b[l_name] else "—", st["td_b"] if liga_pods_b[l_name] else st["td"]),
        ])
    if len(sorted_ligas) > max_ligas_show:
        rest_l = sorted_ligas[max_ligas_show:]
        ru = sum(len(us) for _, us in rest_l)
        rbu = sum(len(liga_bu[ln]) for ln, _ in rest_l)
        rp = sum(liga_p[ln] for ln, _ in rest_l)
        rbp = sum(liga_bp[ln] for ln, _ in rest_l)
        rpod = sum(liga_pods_b[ln] for ln, _ in rest_l)
        liga_rows.append([
            Paragraph(f"Otras {len(rest_l)} Ligas", st["td_l"]),
            Paragraph(str(ru), st["td"]),
            Paragraph(str(rbu), st["td"]),
            Paragraph(fmt_pct(rbu / ru * 100 if ru else 0), st["td"]),
            Paragraph(str(rp), st["td"]),
            Paragraph(str(rbp), st["td"]),
            Paragraph(str(rpod) if rpod else "—", st["td"]),
        ])

    hl_l = [i for i in range(1, min(4, len(liga_rows))) if len(sorted_ligas) >= i and len(liga_bu[sorted_ligas[i - 1][0]]) > 0]
    liga_tbl = Table(liga_rows, colWidths=[42 * mm, 22 * mm, 22 * mm, 26 * mm, 22 * mm, 22 * mm, 26 * mm])
    liga_tbl.setStyle(standard_table_style(len(liga_rows), highlight_brand_rows=hl_l, compact=True))
    story.append(liga_tbl)
    story.append(Spacer(1, 2.0 * mm))

    # Top Clubes
    club_u = defaultdict(set)
    club_bu = defaultdict(set)
    club_bp = Counter()
    club_ligas_map = defaultdict(set)
    for p in parts:
        if p["club"]:
            club_u[p["club"]].add(p["rk"])
            if p["liga"]:
                club_ligas_map[p["club"]].add(p["liga"])
            if p["moto"] == brand:
                club_bu[p["club"]].add(p["rk"])
                club_bp[p["club"]] += 1

    story.append(Paragraph(f"Principales Clubes y Escuelas Deportivas con Actividad {brand}", st["h2_sub"]))
    club_rows = [[
        Paragraph("Club Deportivo / Escuela", st["th_l"]),
        Paragraph("Liga Principal", st["th_l"]),
        Paragraph("Pilotos Club", st["th"]),
        Paragraph(f"Pilotos {brand}", st["th"]),
        Paragraph(f"% Flota {brand}", st["th"]),
        Paragraph(f"Participaciones {brand}", st["th"]),
    ]]
    for cname, cus in sorted(club_u.items(), key=lambda x: (-len(club_bu[x[0]]), -club_bp[x[0]], x[0]))[:8]:
        bu = len(club_bu[cname])
        cu = len(cus)
        cligas = ", ".join(sorted(club_ligas_map[cname])[:2]) or "—"
        club_rows.append([
            Paragraph(cname, st["td_lb"] if bu > 0 else st["td_l"]),
            Paragraph(cligas, st["td_l"]),
            Paragraph(str(cu), st["td"]),
            Paragraph(str(bu), st["td_b"]),
            Paragraph(fmt_pct(bu / cu * 100), st["td_b"]),
            Paragraph(str(club_bp[cname]), st["td_b"]),
        ])

    club_tbl = Table(club_rows, colWidths=[58 * mm, 36 * mm, 20 * mm, 21 * mm, 22 * mm, 25 * mm])
    club_tbl.setStyle(standard_table_style(len(club_rows), compact=True))
    story.append(club_tbl)

    # =========================================================================
    # FICHAS DETALLADAS POR CATEGORÍA (1 PÁGINA POR CATEGORÍA)
    # =========================================================================
    for idx_cat, tc in enumerate(target_cats):
        story.append(PageBreak())
        cp = [p for p in parts if p["categoria"] == tc]
        cu = set(p["rk"] for p in cp)
        cb = sum(1 for p in cp if p["moto"] == brand)
        cu_b = set(p["rk"] for p in cp if p["moto"] == brand)
        vds = ds["categories_validas"][tc]
        st_tables = ds["standings_by_champ_cat"].get(tc, [])

        n_rac = sum(1 for v in vds if v["podio"])
        n_pod_slots = sum(len(v["podio"]) for v in vds)
        wins_c = sum(1 for v in vds for x in v["podio"] if x["pos"] == 1 and x["moto"] == brand)
        pods_c = sum(1 for v in vds for x in v["podio"] if x["moto"] == brand)
        bs = sum(v["starts_by_brand"].get(brand, 0) for v in vds)
        bf = sum(v["fin_by_brand"].get(brand, 0) for v in vds)
        beff_c = (bf / bs * 100) if bs else 0.0

        b_top10_c = sum(sum(1 for r in t["rows"][:10] if r["moto"] == brand) for t in st_tables)
        tot_top10_c = sum(len(t["rows"][:10]) for t in st_tables)
        tot_class_c = sum(len(t["rows"]) for t in st_tables)

        share_c = cb / len(cp) * 100 if cp else 0.0
        is_mono_c = tc in monomarca_cats
        sub_banner = (
            f"Copa Monomarca 100% {brand} · {len(vds)} válidas disputadas"
            if is_mono_c
            else f"Cuota {brand}: {fmt_pct(share_c)} ({cb}/{len(cp)} part.) · {pods_c}/{n_pod_slots} podios"
        )
        story.append(section_banner(f"CATEGORÍA {tc.upper()} — ANÁLISIS {brand.upper()}", sub_banner))
        story.append(Spacer(1, 1.8 * mm))

        cat_kpis = [
            (f"{cb} / {len(cp)}", f"PARTICIPACIONES {brand.upper()}", f"Cuota {fmt_pct(share_c)} ({len(cu_b)}/{len(cu)} pilotos)"),
            (f"{pods_c} / {n_pod_slots}", f"PODIOS DE VÁLIDA {brand.upper()}", f"{wins_c} victorias en {n_rac} válidas"),
            (fmt_pct(beff_c) if bs else "—", "FIABILIDAD EN CARRERA", f"{bf} finalizados de {bs} largadas {brand}"),
            (f"{b_top10_c} / {tot_top10_c}", f"{brand.upper()} EN TOP 10 GEN.", f"{tot_class_c} clasificados acumulados"),
        ]
        story.append(make_kpi_grid(cat_kpis, cols=4))
        story.append(Spacer(1, 1.5 * mm))

        # Párrafo ejecutivo automático de la categoría
        cat_brands = Counter(p["moto"] for p in cp if p["moto"] != "Sin Registro")
        other_b_str = ", ".join(f"{m} ({k})" for m, k in cat_brands.most_common(5) if m != brand)
        intro_cat = (
            f"En <b>{tc}</b> se registraron <b>{len(cp)} participaciones</b> y <b>{len(cu)} pilotos únicos</b> a lo largo de {len(vds)} válida(s). "
            f"La marca <b>{brand}</b> sumó <b>{cb} participaciones ({fmt_pct(share_c)})</b> con <b>{len(cu_b)} pilotos</b>"
            + (f" (compitiendo frente a {other_b_str}). " if other_b_str else " (categoría monomarca). ")
            + f"En resultados de pista cosechó <b>{wins_c} victoria(s)</b> y <b>{pods_c} podio(s)</b>, con una efectividad de llegada del <b>{fmt_pct(beff_c)}</b>."
        )
        is_dense_cat = len(vds) >= 6 or len(st_tables) >= 2
        h2_cat_st = (
            ParagraphStyle("h2_dense", parent=st["h2_sub"], fontSize=8.8, leading=10.5, spaceBefore=1.0 * mm, spaceAfter=0.6 * mm)
            if is_dense_cat else st["h2_sub"]
        )
        body_cat_st = (
            ParagraphStyle("body_dense", parent=st["body"], fontSize=7.9, leading=10.2, spaceAfter=0.9 * mm)
            if is_dense_cat else st["body"]
        )
        td_cat_l = ParagraphStyle("td_cl", parent=st["td_l"], fontSize=6.8 if is_dense_cat else 7.4, leading=8.1 if is_dense_cat else 9.1)
        td_cat_lb = ParagraphStyle("td_clb", parent=st["td_lb"], fontSize=6.8 if is_dense_cat else 7.4, leading=8.1 if is_dense_cat else 9.1)
        story.append(Paragraph(intro_cat, body_cat_st))

        # Tabla 1: Resumen por válida
        has_any_pole = any(v["pole"] is not None for v in vds)
        story.append(Paragraph("Desempeño por Válida y Récords de Pista", h2_cat_st))
        if has_any_pole:
            v_rows = [[
                Paragraph("Válida", st["th_l"]),
                Paragraph("Inscr.", st["th"]),
                Paragraph(f"Motos {brand}", st["th"]),
                Paragraph("Grilla / Fin.", st["th"]),
                Paragraph("Pole Position (Tiempo)", st["th_l"]),
                Paragraph("Vuelta Rápida Carrera", st["th_l"]),
                Paragraph("Dif. 1°-2°", st["th"]),
            ]]
            for vd in vds:
                bc = vd["marcas_inscritos"].get(brand, 0)
                bpct = bc / vd["inscritos_totales"] * 100 if vd["inscritos_totales"] else 0
                pole_t = f"#{vd['pole']['numero']} {vd['pole']['nombre']} ({vd['pole']['moto']}) · {vd['pole']['tiempo']}" if vd["pole"] else "Grilla directa / Sin Q"
                fl = vd["mejor_vuelta_carrera"]
                fl_t = f"#{fl['numero']} {fl['nombre']} ({fl['moto']}) · {fl['tiempo']}" if fl else "—"
                gap_t = f"{vd['gap_1_2']} s" if (vd["gap_1_2"] and "vuelta" not in vd["gap_1_2"].lower() and ":" not in vd["gap_1_2"]) else (vd["gap_1_2"] or "—")
                v_rows.append([
                    Paragraph(vd["valida_short"], td_cat_l),
                    Paragraph(str(vd["inscritos_totales"]), st["td"]),
                    Paragraph(f"{bc} ({fmt_pct(bpct)})", st["td_b"] if bc else st["td"]),
                    Paragraph(f"{vd['grilla_carrera']}/{vd['finalizados']}", st["td"]),
                    Paragraph(pole_t, td_cat_l),
                    Paragraph(fl_t, td_cat_l),
                    Paragraph(gap_t, st["td_b"]),
                ])
            vtbl = Table(v_rows, colWidths=[33 * mm, 12 * mm, 22 * mm, 15 * mm, 43 * mm, 42 * mm, 15 * mm])
        else:
            v_rows = [[
                Paragraph("Válida (Sede)", st["th_l"]),
                Paragraph("Inscr.", st["th"]),
                Paragraph(f"Motos {brand}", st["th"]),
                Paragraph("Larg. / Fin.", st["th"]),
                Paragraph("Ganador Válida (Marca)", st["th_l"]),
                Paragraph("Vuelta Rápida Carrera", st["th_l"]),
            ]]
            for vd in vds:
                bc = vd["marcas_inscritos"].get(brand, 0)
                bpct = bc / vd["inscritos_totales"] * 100 if vd["inscritos_totales"] else 0
                win_t = f"#{vd['podio'][0]['numero']} {vd['podio'][0]['nombre']} ({vd['podio'][0]['moto']})" if vd["podio"] else "—"
                fl = vd["mejor_vuelta_carrera"]
                fl_t = f"#{fl['numero']} {fl['nombre']} ({fl['moto']}) · {fl['tiempo']}" if fl else "—"
                v_rows.append([
                    Paragraph(vd["valida_short"], td_cat_l),
                    Paragraph(str(vd["inscritos_totales"]), st["td"]),
                    Paragraph(f"{bc} ({fmt_pct(bpct)})", st["td_b"] if bc else st["td"]),
                    Paragraph(f"{vd['grilla_carrera']}/{vd['finalizados']}", st["td"]),
                    Paragraph(win_t, td_cat_l),
                    Paragraph(fl_t, td_cat_l),
                ])
            vtbl = Table(v_rows, colWidths=[38 * mm, 14 * mm, 24 * mm, 18 * mm, 46 * mm, 42 * mm])

        vtbl.setStyle(standard_table_style(len(v_rows), compact=True, ultra_compact=is_dense_cat))
        story.append(vtbl)
        story.append(Spacer(1, (0.8 if is_dense_cat else 1.4) * mm))

        # Tabla 2: Podios oficiales de válida (<=3 válidas: 9 filas detalladas; >=4 válidas: 1 fila por válida con 1°, 2° y 3°)
        if len(vds) <= 3:
            story.append(Paragraph("Podios Oficiales por Válida", h2_cat_st))
            pod_rows = [[
                Paragraph("Válida", st["th"]),
                Paragraph("Pos.", st["th"]),
                Paragraph("N°", st["th"]),
                Paragraph("Piloto", st["th_l"]),
                Paragraph("Liga", st["th_l"]),
                Paragraph("Marca", st["th"]),
                Paragraph("Mejor Vuelta", st["th"]),
                Paragraph("Dif. / Pts", st["th"]),
            ]]
            hl_pod = []
            rcur = 1
            for vd in vds:
                for pr in vd["podio"]:
                    if pr["moto"] == brand:
                        hl_pod.append(rcur)
                    pod_rows.append([
                        Paragraph(f"Válida {vd['valida']}", st["td_b"] if pr["pos"] == 1 else st["td"]),
                        Paragraph(f"{pr['pos']}°", st["td_b"]),
                        Paragraph(str(pr["numero"]), st["td"]),
                        Paragraph(pr["nombre"], st["td_lb"] if pr["moto"] == brand else st["td_l"]),
                        Paragraph(pr["liga"], st["td_l"]),
                        Paragraph(pr["moto"], st["td_b"] if pr["moto"] == brand else st["td"]),
                        Paragraph(pr["mejor_tm"], st["td"]),
                        Paragraph(pr["dif"], st["td"]),
                    ])
                    rcur += 1
            ptbl = Table(pod_rows, colWidths=[18 * mm, 11 * mm, 12 * mm, 54 * mm, 29 * mm, 20 * mm, 20 * mm, 18 * mm])
            ptbl.setStyle(standard_table_style(len(pod_rows), highlight_brand_rows=hl_pod, compact=True))
            story.append(ptbl)
        else:
            story.append(Paragraph("Cuadro de Podios por Válida (1°, 2° y 3°)", h2_cat_st))
            pod_rows = [[
                Paragraph("Válida", st["th_l"]),
                Paragraph("1° Oro (Marca)", st["th_l"]),
                Paragraph("2° Plata (Marca)", st["th_l"]),
                Paragraph("3° Bronce (Marca)", st["th_l"]),
            ]]
            hl_pod = []
            for r_i, vd in enumerate(vds, 1):
                cells = [Paragraph(vd["valida_short"], td_cat_lb)]
                has_b = False
                for pos_k in (0, 1, 2):
                    if pos_k < len(vd["podio"]):
                        pr = vd["podio"][pos_k]
                        if pr["moto"] == brand:
                            has_b = True
                        cells.append(Paragraph(f"#{pr['numero']} {pr['nombre']} (<b>{pr['moto']}</b>)", td_cat_lb if pr["moto"] == brand else td_cat_l))
                    else:
                        cells.append(Paragraph("—", st["td"]))
                if has_b:
                    hl_pod.append(r_i)
                pod_rows.append(cells)
            ptbl = Table(pod_rows, colWidths=[34 * mm, 50 * mm, 49 * mm, 49 * mm])
            ptbl.setStyle(standard_table_style(len(pod_rows), highlight_brand_rows=hl_pod, compact=True, ultra_compact=is_dense_cat))
            story.append(ptbl)

        story.append(Spacer(1, (0.8 if is_dense_cat else 1.4) * mm))

        # Tabla(s) 3: Clasificación General Acumulada
        is_last_cat = (idx_cat == len(target_cats) - 1)
        if len(vds) >= 6 and len(st_tables) >= 2:
            story.append(PageBreak())
            story.append(section_banner(
                f"CLASIFICACIONES GENERALES — {tc.upper()} ({brand.upper()})",
                "Tablas acumuladas oficiales de Primer y Segundo Semestre",
            ))
            story.append(Spacer(1, 2.0 * mm))

        for st_idx, st_tbl in enumerate(st_tables):
            gs = st_tbl["rows"]
            if len(st_tables) == 1:
                if is_mono_c and len(gs) <= 13 and len(vds) <= 3 and not is_last_cat:
                    max_g = len(gs)
                else:
                    max_g = 8 if is_last_cat else 10
            else:
                max_g = 8 if not (is_last_cat and st_idx == len(st_tables) - 1) else 7

            g_sub = gs[:max_g]
            est_lbl = "Final" if st_tbl["finalizado"] else "Parcial (En curso)"
            hdr_lbl = (
                f"Clasificación General {est_lbl} — {st_tbl['semestre']} (Top {len(g_sub)} de {len(gs)})"
                if len(g_sub) < len(gs)
                else f"Clasificación General {est_lbl} — {st_tbl['semestre']} ({len(gs)} pilotos)"
            )
            story.append(Paragraph(hdr_lbl, h2_cat_st))

            vhdrs = st_tbl["v_headers"]
            has_b_col = st_tbl["has_bonus"]
            head_cells = [
                Paragraph("Pos.", st["th"]),
                Paragraph("N°", st["th"]),
                Paragraph("Piloto", st["th_l"]),
                Paragraph("Liga", st["th_l"]),
                Paragraph("Club Deportivo", st["th_l"]),
                Paragraph("Marca", st["th"]),
            ] + [Paragraph(vh, st["th"]) for vh in vhdrs]
            if has_b_col:
                head_cells.append(Paragraph("Bono", st["th"]))
            head_cells.append(Paragraph("Total", st["th"]))

            g_rows = [head_cells]
            hl_gen = []
            gold_gen = []
            for r_i, gr in enumerate(g_sub, 1):
                if gr["pos"] == 1:
                    gold_gen.append(r_i)
                elif gr["moto"] == brand:
                    hl_gen.append(r_i)
                row_cells = [
                    Paragraph(f"{gr['pos']}°", st["td_b"]),
                    Paragraph(str(gr["numero"]), st["td"]),
                    Paragraph(gr["nombre"], st["td_lb"] if gr["moto"] == brand else st["td_l"]),
                    Paragraph(gr["liga"], st["td_l"]),
                    Paragraph(gr["club"][:23] + ("…" if len(gr["club"]) > 23 else ""), st["td_l"]),
                    Paragraph(gr["moto"], st["td_b"] if gr["moto"] == brand else st["td"]),
                ] + [Paragraph(fmt_pts(pv), st["td"]) for pv in gr["por_valida"]]
                if has_b_col:
                    row_cells.append(Paragraph(f"+{fmt_pts(gr['bono'])}" if gr["bono"] else "—", st["td"]))
                row_cells.append(Paragraph(fmt_pts(gr["total"]), st["td_b"]))
                g_rows.append(row_cells)

            # Cálculo dinámico de anchos exactos sumando 182 mm (con Marca fija en 17.5 mm para nunca partir palabras)
            n_v = len(vhdrs)
            v_col_w = 7.5
            bono_w = 10.5 if has_b_col else 0.0
            tot_w = 11.5
            pos_no_marca_w = 9.5 + 10.5 + 17.5
            flex_w = 182.0 - pos_no_marca_w - (n_v * v_col_w + bono_w + tot_w)
            c_widths = [
                9.5 * mm,
                10.5 * mm,
                (flex_w * 0.42) * mm,
                (flex_w * 0.23) * mm,
                (flex_w * 0.35) * mm,
                17.5 * mm,
            ] + [v_col_w * mm] * n_v + ([bono_w * mm] if has_b_col else []) + [tot_w * mm]

            gtbl = Table(g_rows, colWidths=c_widths)
            gtbl.setStyle(standard_table_style(len(g_rows), highlight_brand_rows=hl_gen, gold_top_rows=gold_gen, compact=True, ultra_compact=is_dense_cat))
            story.append(gtbl)
            if st_idx < len(st_tables) - 1:
                story.append(Spacer(1, 0.9 * mm))

        if is_last_cat:
            story.append(Spacer(1, 2.0 * mm))
            sig_p = ParagraphStyle("sigp", fontName=FONT_REG, fontSize=7.4, leading=9.6, textColor=C_SLATE_700, alignment=TA_CENTER)
            sig_b = ParagraphStyle("sigb", fontName=FONT_BOLD, fontSize=8.3, leading=10.6, textColor=C_NAVY_DARK, alignment=TA_CENTER)
            sig_tbl = Table([[
                [
                    Paragraph("CERTIFICACIÓN TÉCNICA Y ESTADÍSTICA OFICIAL", sig_b),
                    Spacer(1, 0.7 * mm),
                    Paragraph(
                        f"Datos consolidados a partir de las planillas oficiales de cronometraje electrónico y resultados homologados de {scope_sub} — Federación Colombiana de Motociclismo.",
                        sig_p,
                    ),
                    Spacer(1, 1.3 * mm),
                    Paragraph("<b>Mauricio Sánchez Aguilar</b> · Jefe de Cronometraje — Comisión de Juzgamiento FEDEMOTO", sig_b),
                    Paragraph("Federación Colombiana de Motociclismo · Correo oficial: <b>cronometraje@fedemoto.org</b>", sig_p),
                ]
            ]], colWidths=[182 * mm])
            sig_tbl.setStyle(TableStyle([
                ("BACKGROUND", (0, 0), (-1, -1), C_SLATE_50),
                ("BOX", (0, 0), (-1, -1), 0.9, C_NAVY),
                ("LINEABOVE", (0, 0), (-1, 0), 2.0, C_GOLD),
                ("TOPPADDING", (0, 0), (-1, -1), 1.7 * mm),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 1.7 * mm),
                ("LEFTPADDING", (0, 0), (-1, -1), 4 * mm),
                ("RIGHTPADDING", (0, 0), (-1, -1), 4 * mm),
            ]))
            story.append(KeepTogether([sig_tbl]))

    def draw_hf(canvas, doc_obj):
        canvas.saveState()
        w, h = A4
        pnum = canvas.getPageNumber()
        if pnum > 1:
            canvas.setFillColor(C_NAVY)
            canvas.rect(0, h - 15 * mm, w, 15 * mm, stroke=0, fill=1)
            canvas.setFillColor(C_GOLD)
            canvas.rect(0, h - 15.8 * mm, w, 0.8 * mm, stroke=0, fill=1)

            if os.path.isfile(LOGO_PATH):
                with PILImage.open(LOGO_PATH) as im:
                    asp = im.size[0] / float(im.size[1])
                lh = 9.6 * mm
                lw = lh * asp
                canvas.setFillColor(C_WHITE)
                canvas.roundRect(13.5 * mm, h - 13.1 * mm, lw + 2.0 * mm, lh + 1.6 * mm, 1.5 * mm, stroke=0, fill=1)
                canvas.drawImage(LOGO_PATH, 14.5 * mm, h - 12.3 * mm, width=lw, height=lh, mask="auto", preserveAspectRatio=True)

            canvas.setFillColor(C_WHITE)
            canvas.setFont(FONT_BOLD, 8.5)
            canvas.drawString(28 * mm, h - 7.2 * mm, "FEDERACIÓN COLOMBIANA DE MOTOCICLISMO — COMISIÓN DE JUZGAMIENTO")
            canvas.setFont(FONT_REG, 7.3)
            canvas.setFillColor(colors.HexColor("#DBEAFE"))
            canvas.drawString(28 * mm, h - 11.5 * mm, f"Informe Ejecutivo de Participación y Rendimiento Deportivo · Marca {brand.upper()} — {scope_sub}")

            canvas.setFillColor(C_GOLD)
            canvas.setFont(FONT_BOLD, 7.8)
            canvas.drawRightString(w - 14 * mm, h - 9.5 * mm, mod_principal.upper())

        canvas.setStrokeColor(C_SLATE_200)
        canvas.setLineWidth(0.6)
        canvas.line(14 * mm, 12.5 * mm, w - 14 * mm, 12.5 * mm)
        canvas.setFillColor(C_SLATE_500)
        canvas.setFont(FONT_REG, 7.0)
        canvas.drawString(
            14 * mm,
            8.2 * mm,
            "FEDEMOTO · Mauricio Sánchez Aguilar — Jefe de Cronometraje (Comisión de Juzgamiento) · cronometraje@fedemoto.org",
        )
        canvas.setFont(FONT_BOLD, 7.3)
        canvas.setFillColor(C_NAVY)
        canvas.drawRightString(w - 14 * mm, 8.2 * mm, f"Página {pnum}")
        canvas.restoreState()

    doc = BaseDocTemplate(
        output_pdf,
        pagesize=A4,
        leftMargin=14 * mm,
        rightMargin=14 * mm,
        topMargin=18 * mm,
        bottomMargin=15 * mm,
        title=f"Informe Ejecutivo Marca {brand} — {scope_sub} | FEDEMOTO",
        author="Mauricio Sánchez Aguilar - Jefe de Cronometraje FEDEMOTO",
        subject=f"Análisis de Participación y Rendimiento Deportivo {brand} en {scope_sub}",
    )
    frame_cover = Frame(14 * mm, 15 * mm, A4[0] - 28 * mm, A4[1] - 25 * mm, id="cover_f", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)
    frame_later = Frame(14 * mm, 15 * mm, A4[0] - 28 * mm, A4[1] - 34 * mm, id="later_f", topPadding=0, bottomPadding=0, leftPadding=0, rightPadding=0)

    def on_first(canvas, d):
        draw_hf(canvas, d)
        d.handle_nextPageTemplate("LaterPages")

    doc.addPageTemplates([
        PageTemplate(id="FirstPage", frames=[frame_cover], onPage=on_first),
        PageTemplate(id="LaterPages", frames=[frame_later], onPage=draw_hf),
    ])
    doc.build(story)

    summary_payload = {
        "output_pdf": os.path.abspath(output_pdf),
        "marca": brand,
        "ambito": scope_sub,
        "categorias_evaluadas": target_cats,
        "validas_evaluadas": len(ds["valida_sequence"]),
        "participaciones_totales_bloque": tot_parts,
        "participaciones_marca": brand_parts,
        "cuota_marca_pct": round(brand_parts / tot_parts * 100, 1) if tot_parts else 0.0,
        "pilotos_unicos_bloque": len(u_riders),
        "pilotos_unicos_marca": len(u_brand_riders),
        "victorias_valida_marca": f"{brand_wins}/{total_races}",
        "podios_valida_marca": f"{brand_podiums}/{total_podium_slots}",
        "titulos_o_lideratos": f"{len(brand_titles_list)}/{total_championship_tables}",
        "cupos_top10_general": f"{brand_top10_slots}/{total_top10_slots}",
        "ligas_con_marca": len(ligas_brand_set),
        "clubes_con_marca": len(clubs_brand_set),
    }
    return summary_payload


def print_catalog():
    annual = gia.aggregate_data()
    print("=== ÁMBITOS DISPONIBLES EN FEDEMOTO ===")
    print("Campeonatos individuales (--ambito):")
    for c in grg.CHAMPIONSHIPS:
        est = "Finalizado" if c.get("final_valida_bonus", 0) >= 8 else "En curso"
        print(f"  - {c['id']:20s} -> {c['modalidad']} ({c['campeonato']}) | {len(c['validas'])} válidas | {est}")
    print("\nModalidades completas (--ambito):")
    for m, md in annual["modalidades"].items():
        top_b = ", ".join(f"{x['marca']} ({x['participaciones']})" for x in md["marcas"][:6])
        cats = ", ".join(x["categoria"] for x in md["categorias"])
        print(f"  - {m}: {md['participaciones']} part., {md['pilotos_unicos']} pilotos")
        print(f"      Marcas principales: {top_b}")
        print(f"      Categorías ({len(md['categorias'])}): {cats}")


def main():
    parser = argparse.ArgumentParser(
        description="Genera el Informe Ejecutivo en PDF para una marca en cualquier campeonato o modalidad de FEDEMOTO."
    )
    parser.add_argument("--list", action="store_true", help="Lista campeonatos, modalidades, categorías y marcas disponibles.")
    parser.add_argument("--marca", "-m", type=str, help="Nombre de la marca OEM (ej. Bajaj, Yamaha, KTM, Suzuki, Husqvarna, Honda).")
    parser.add_argument(
        "--ambito", "--campeonato", "--modalidad", "-a",
        dest="ambito",
        type=str,
        help="Campeonato o modalidad (ej. 'GP Colombia', 'Enduro', 'Motocross', 'motocross_1s', 'velocidad_2s', 'Velotierra').",
    )
    parser.add_argument(
        "--categorias", "-c",
        type=str,
        default="auto",
        help="Categorías separadas por coma, 'todas' para incluir todas, o 'auto' (por defecto) para las categorías donde participa la marca.",
    )
    parser.add_argument("--output", "-o", type=str, default=None, help="Ruta opcional del archivo PDF de salida.")
    parser.add_argument("--json-out", type=str, default=None, help="Ruta opcional para exportar el resumen de KPIs en JSON.")

    args = parser.parse_args()
    if args.list:
        print_catalog()
        return

    if not args.marca or not args.ambito:
        parser.error("Se requieren --marca y --ambito (o use --list para consultar opciones).")

    try:
        summary = generate_brand_pdf(
            brand_raw=args.marca,
            scope_raw=args.ambito,
            categorias_raw=args.categorias,
            output_pdf=args.output,
        )
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        sys.exit(1)

    if args.json_out:
        os.makedirs(os.path.dirname(os.path.abspath(args.json_out)), exist_ok=True)
        with open(args.json_out, "w", encoding="utf-8") as jf:
            json.dump(summary, jf, ensure_ascii=False, indent=2)

    print(f"PDF generado exitosamente: {summary['output_pdf']}")
    print(
        f"Resumen [{summary['marca']} | {summary['ambito']}]: "
        f"{summary['participaciones_marca']}/{summary['participaciones_totales_bloque']} part. ({summary['cuota_marca_pct']}%), "
        f"{summary['pilotos_unicos_marca']} pilotos, podios {summary['podios_valida_marca']}, "
        f"1° general {summary['titulos_o_lideratos']}"
    )


if __name__ == "__main__":
    main()
