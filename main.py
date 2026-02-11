import streamlit as st
import folium
from streamlit_folium import st_folium
import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry
import warnings
import os
from dotenv import load_dotenv
import vertexai
from vertexai.generative_models import GenerativeModel, Part
import pandas as pd
import io
import zipfile
from datetime import datetime
from fpdf import FPDF
import math
from concurrent.futures import ThreadPoolExecutor

# =========================================================
# 1. Configuration & Initialization
# =========================================================
load_dotenv()
warnings.filterwarnings("ignore", category=UserWarning, module="vertexai")

MAPS_API_KEY = os.getenv("MAPS_API_KEY")
PROJECT_ID = os.getenv("PROJECT_ID")

model = None
if PROJECT_ID:
    try:
        vertexai.init(project=PROJECT_ID, location="us-central1")
        model = GenerativeModel("gemini-2.0-flash-001")
    except Exception as e:
        st.error(f"Vertex AIの初期化に失敗しました: {e}")

st.set_page_config(page_title="Fieldwork supporter", layout="wide")

# ---------------------------------------------------------
# Session State
# ---------------------------------------------------------
if 'results' not in st.session_state: st.session_state.results = []
if 'panos' not in st.session_state: st.session_state.panos = {}
if 'manual_added_ids' not in st.session_state: st.session_state.manual_added_ids = set()
if 'exclude_ids' not in st.session_state: st.session_state.exclude_ids = set()
if 'map_center' not in st.session_state: st.session_state.map_center = [35.134, 139.617]
if 'map_zoom' not in st.session_state: st.session_state.map_zoom = 15

# =========================================================
# 2. Utilities
# =========================================================
def get_session():
    s = requests.Session()
    retries = Retry(total=3, backoff_factor=1, status_forcelist=[500, 502, 503, 504])
    s.mount("https://", HTTPAdapter(max_retries=retries))
    return s

def get_distance(p1, p2):
    R = 6371000
    phi1, phi2 = math.radians(p1[0]), math.radians(p2[0])
    dphi = math.radians(p2[0] - p1[0])
    dlamb = math.radians(p2[1] - p1[1])
    a = math.sin(dphi/2)**2 + math.cos(phi1)*math.cos(phi2)*math.sin(dlamb/2)**2
    return R * 2 * math.atan2(math.sqrt(a), math.sqrt(1-a))

# ---------------------------------------------------------
# Calculate travel direction (bearing / azimuth)
# ---------------------------------------------------------
def calculate_bearing(p1, p2):
    lat1, lon1 = math.radians(p1[0]), math.radians(p1[1])
    lat2, lon2 = math.radians(p2[0]), math.radians(p2[1])
    d_lon = lon2 - lon1
    y = math.sin(d_lon) * math.cos(lat2)
    x = math.cos(lat1) * math.sin(lat2) - math.sin(lat1) * math.cos(lat2) * math.cos(d_lon)
    bearing = math.atan2(y, x)
    return (math.degrees(bearing) + 360) % 360

def fetch_streetview_metadata(point_info):
    # point_info: (lat, lng, bearing)
    lat, lng, bearing = point_info
    s = get_session()
    url = f"https://maps.googleapis.com/maps/api/streetview/metadata?location={lat},{lng}&key={MAPS_API_KEY}"
    try:
        data = s.get(url, timeout=3).json()
        if data.get("status") == "OK":
            # Prefer road direction (bearing) as yaw
            return {"id": data["pano_id"], "lat": data["location"]["lat"], "lng": data["location"]["lng"], "yaw": bearing}
    except:
        return None
    return None

def process_single_pano(item, query, idx):
    if model is None:
        return None

    pid, p = item
    sv_url = f"https://maps.googleapis.com/maps/api/streetview?size=640x480&pano={pid}&heading={p['yaw']}&fov=100&key={MAPS_API_KEY}"
    try:
        img_res = requests.get(sv_url, timeout=10)
        image_part = Part.from_data(data=img_res.content, mime_type="image/jpeg")
        prompt = f"Does this image contain '{query}'? Answer 'Yes' or 'No' and explain the reason in one sentence in Japanese."
        response = model.generate_content([image_part, prompt])
        return {
            "id": pid, "no": idx+1, "lat": p["lat"], "lng": p["lng"],
            "img": img_res.content, "is_found": "Yes" in response.text, "reason": response.text
        }
    except:
        return None

# ---------------------------------------------------------
# Overpass API failover + debug visibility
# ---------------------------------------------------------
OVERPASS_SERVERS = [
    "https://overpass.kumi.systems/api/interpreter",
    "https://lz4.overpass-api.de/api/interpreter",
    "https://overpass-api.de/api/interpreter",
]

def fetch_overpass_json(query: str, timeout_sec: int = 90):
    last_err = None
    debug_lines = []
    for server in OVERPASS_SERVERS:
        try:
            r = requests.post(server, data=query, timeout=timeout_sec)
            ct = (r.headers.get("Content-Type") or "").lower()
            preview = (r.text or "")[:300].replace("\n", " ")
            debug_lines.append(f"- server={server} status={r.status_code} content-type={ct} preview='{preview}'")

            if r.status_code != 200:
                last_err = RuntimeError(f"HTTP {r.status_code}")
                continue

            if "json" not in ct:
                try:
                    return r.json(), debug_lines
                except Exception as e:
                    last_err = e
                    continue

            return r.json(), debug_lines

        except Exception as e:
            last_err = e
            debug_lines.append(f"- server={server} exception={repr(e)}")
            continue

    raise RuntimeError("Overpass failed on all mirrors.\n" + "\n".join(debug_lines) + f"\nlast_error={repr(last_err)}")

# =========================================================
# 3. Main UI
# =========================================================
st.title("フィールド調査支援ツール")

tab_plan, tab_result = st.tabs(["🎯 1. 範囲指定 & 撮影地点表示", "📊 2. AI探索 & 結果確認"])

with tab_plan:
    col_map1, col_ctrl1 = st.columns([2, 1])
    with col_map1:
        st.subheader("調査エリアを地図で表示してください")
        m1 = folium.Map(location=st.session_state.map_center, zoom_start=st.session_state.map_zoom)
        for pid, p in st.session_state.panos.items():
            folium.CircleMarker([p['lat'], p['lng']], radius=4, color='blue', fill=True, opacity=0.6).add_to(m1)
        map_data1 = st_folium(m1, width=None, height=500, use_container_width=True, key="map_range")

    with col_ctrl1:
        st.subheader("スキャン設定")
        interval_m = st.select_slider("スキャン間隔 (メートル)", options=[50, 200, 500, 2000], value=50)

        # -------------------------------------------------
        # Option to include small/local roads
        # -------------------------------------------------
        include_small_roads = st.checkbox("小規模道路（生活道路など）を含む", value=False)

        if st.button("撮影地点をスキャン", type="primary", use_container_width=True):
            if map_data1 and map_data1.get("bounds"):
                st.session_state.map_center = [map_data1["center"]["lat"], map_data1["center"]["lng"]]
                st.session_state.map_zoom = map_data1["zoom"]
                st.session_state.results = []
                st.session_state.panos = {}

                bounds = map_data1["bounds"]
                sw, ne = bounds['_southWest'], bounds['_northEast']

                with st.spinner("道路網データを取得中 (Overpass API)..."):
                    if include_small_roads:
                        overpass_query = f"""
                        [out:json][timeout:25];
                        (way["highway"]({sw['lat']},{sw['lng']},{ne['lat']},{ne['lng']}););
                        out body; >; out skel qt;
                        """
                    else:
                        overpass_query = f"""
                        [out:json][timeout:25];
                        (
                        way["highway"~"^(primary|secondary|tertiary|trunk|unclassified)$"]({sw['lat']},{sw['lng']},{ne['lat']},{ne['lng']});
                        );
                        out body; >; out skel qt;
                        """

                    try:
                        osm_res, dbg = fetch_overpass_json(overpass_query, timeout_sec=90)

                        nodes = {
                            n["id"]: (n["lat"], n["lon"])
                            for n in osm_res.get("elements", [])
                            if n.get("type") == "node"
                        }

                        raw_points = []
                        for el in osm_res.get("elements", []):
                            if el.get("type") == "way":
                                path_nodes = [nodes[nid] for nid in el.get("nodes", []) if nid in nodes]
                                for i in range(len(path_nodes) - 1):
                                    p1, p2 = path_nodes[i], path_nodes[i + 1]
                                    current_bearing = calculate_bearing(p1, p2)
                                    dist = get_distance(p1, p2)
                                    raw_points.append((p1[0], p1[1], current_bearing))
                                    if dist > interval_m:
                                        steps = int(dist / interval_m)
                                        for s in range(1, steps):
                                            frac = s / steps
                                            interp_lat = p1[0] + (p2[0] - p1[0]) * frac
                                            interp_lng = p1[1] + (p2[1] - p1[1]) * frac
                                            raw_points.append((interp_lat, interp_lng, current_bearing))

                    except Exception as e:
                        st.error(f"OSMデータの取得に失敗しました: {e}")
                        raw_points = []

                if raw_points:
                    all_snapped = []
                    with st.spinner(f"道路網に吸着中 ({len(raw_points)}地点)..."):
                        for i in range(0, len(raw_points), 100):
                            batch = raw_points[i:i+100]
                            path_str = "|".join([f"{p[0]},{p[1]}" for p in batch])
                            url = f"https://roads.googleapis.com/v1/snapToRoads?path={path_str}&interpolate=false&key={MAPS_API_KEY}"
                            try:
                                res = requests.get(url, timeout=10).json()
                                if "snappedPoints" in res:
                                    for sp in res["snappedPoints"]:
                                        slat, slng = sp["location"]["latitude"], sp["location"]["longitude"]
                                        orig_idx = sp.get("originalIndex", 0)
                                        sbearing = batch[orig_idx][2] if orig_idx < len(batch) else 0
                                        if sw['lat'] <= slat <= ne['lat'] and sw['lng'] <= slng <= ne['lng']:
                                            all_snapped.append((slat, slng, sbearing))
                            except:
                                continue

                    with st.spinner(f"ストリートビュー確認中..."):
                        unique_panos = {}
                        with ThreadPoolExecutor(max_workers=40) as exe:
                            meta_results = list(exe.map(fetch_streetview_metadata, all_snapped))
                        for mr in meta_results:
                            if mr and mr["id"] not in unique_panos:
                                if all(
                                    get_distance([mr['lat'], mr['lng']], [ex['lat'], ex['lng']]) > (interval_m * 0.8)
                                    for ex in unique_panos.values()
                                ):
                                    unique_panos[mr["id"]] = mr
                        st.session_state.panos = unique_panos
                st.rerun()

with tab_result:
    col_map2, col_ctrl2 = st.columns([2, 1])
    with col_map2:
        st.subheader("解析マップ")
        m2 = folium.Map(location=st.session_state.map_center, zoom_start=st.session_state.map_zoom)
        for pid, p in st.session_state.panos.items():
            folium.CircleMarker([p['lat'], p['lng']], radius=3, color='blue', fill=True, opacity=0.4).add_to(m2)

        effective_found = [
            r for r in st.session_state.results
            if (r['is_found'] or r['id'] in st.session_state.manual_added_ids)
            and r['id'] not in st.session_state.exclude_ids
        ]
        for r in effective_found:
            folium.Marker(
                [r['lat'], r['lng']],
                icon=folium.Icon(color='red', icon='info-sign'),
                popup=f"No.{r['no']}"
            ).add_to(m2)
        st_folium(m2, width=None, height=500, use_container_width=True, key="map_execution")

    with col_ctrl2:
        st.subheader("🚀 AI探索実行")
        query = st.text_input("Geminiへの指示", value="道路沿いに自然の岩石が露出した崖")
        if st.button("AI探索を開始", type="primary", use_container_width=True):
            if model is None:
                st.error("Vertex AI / Gemini の初期化に失敗しているため、AI探索を実行できません。PROJECT_ID 等を確認してください。")
            elif not st.session_state.panos:
                st.warning("先に地点を特定してください。")
            else:
                st.session_state.results = []
                pano_items = list(st.session_state.panos.items())
                with st.status("AI並列解析中...") as status:
                    with ThreadPoolExecutor(max_workers=10) as executor:
                        futures = [executor.submit(process_single_pano, item, query, idx) for idx, item in enumerate(pano_items)]
                        temp_results = [f.result() for f in futures if f.result() is not None]
                    st.session_state.results = temp_results
                    status.update(label="解析完了!", state="complete")
                st.rerun()

    if len(st.session_state.results) > 0:
        st.divider()
        current_found = [
            r for r in st.session_state.results
            if (r['is_found'] or r['id'] in st.session_state.manual_added_ids)
            and r['id'] not in st.session_state.exclude_ids
        ]

        # -------------------------------------------------
        # Export only "other points" option
        # -------------------------------------------------
        not_found_list = [r for r in st.session_state.results if r not in current_found]

        st.subheader("📥 一括ダウンロード")

        export_others_only = st.checkbox("その他の地点のみエクスポート", value=False)

        # Switch export targets
        export_targets = not_found_list if export_others_only else current_found

        ts = datetime.now().strftime("%Y%m%d_%H%M")

        if export_targets:
            dl_col1, dl_col2, dl_col3, dl_col4 = st.columns(4)
            with dl_col1:
                if st.button("📑 PDF Report"):
                    pdf = FPDF()
                    for r in export_targets:
                        pdf.add_page(); pdf.set_font("Arial", "B", 16)
                        pdf.cell(0, 10, f"No.{r['no']} - {r['lat']}, {r['lng']}", ln=True)
                        map_url = f"https://www.google.com/maps/@?api=1&map_action=pano&pano={r['id']}"
                        pdf.set_text_color(0,0,255); pdf.set_font("Arial", "U", 12)
                        pdf.cell(0, 10, "View on Street View", ln=True, link=map_url)
                        pdf.set_text_color(0,0,0); pdf.set_font("Arial", "", 12)
                        tmp_img = f"tmp_{r['id']}.jpg"
                        with open(tmp_img, "wb") as f: f.write(r['img'])
                        pdf.image(tmp_img, x=10, y=35, w=180); os.remove(tmp_img)
                        pdf.set_y(175)
                        pdf.multi_cell(0, 10, f"Location No: {r['no']}")
                    st.download_button("Download PDF", bytes(pdf.output()), f"report_{ts}.pdf")

            with dl_col2:
                csv_df = pd.DataFrame([{
                    "No": r['no'], "Lat": r['lat'], "Lng": r['lng'],
                    "Reason": r['reason'],
                    "URL": f"https://www.google.com/maps/@?api=1&map_action=pano&pano={r['id']}"
                } for r in export_targets])
                st.download_button("📊 CSV Data", csv_df.to_csv(index=False, encoding='utf-8-sig'), f"data_{ts}.csv")

            with dl_col3:
                kml = f"""<?xml version="1.0" encoding="UTF-8"?>
                <kml xmlns="http://www.opengis.net/kml/2.2"><Document>
                {" ".join([f'<Placemark><name>No.{r["no"]}</name><description>{r["reason"]}</description><Point><coordinates>{r["lng"]},{r["lat"]},0</coordinates></Point></Placemark>' for r in export_targets])}
                </Document></kml>"""
                st.download_button("🗺️ KML (Google Earth)", kml, f"points_{ts}.kml")

            with dl_col4:
                buf = io.BytesIO()
                with zipfile.ZipFile(buf, "w") as z:
                    for r in export_targets:
                        z.writestr(f"No_{r['no']}_{r['id']}.jpg", r['img'])
                st.download_button("📦 Images ZIP", buf.getvalue(), f"images_{ts}.zip")
        else:
            st.info("エクスポート対象の地点がありません。")

        st.divider()
        t_a, t_b = st.tabs(["ターゲット発見地点", "その他の地点"])
        with t_a:
            if not current_found: st.info("No targets detected.")
            cols = st.columns(2)
            for i, r in enumerate(current_found):
                with cols[i % 2]:
                    st.image(r['img'], caption=f"No.{r['no']} ({r['lat']}, {r['lng']})")
                    st.success(f"**AI Reason:** {r['reason']}")
                    if st.button("🗑️ 除外", key=f"del_{r['id']}"):
                        st.session_state.exclude_ids.add(r['id'])
                        st.rerun()
        with t_b:
            if not not_found_list: st.info("No other points.")
            cols = st.columns(3)
            for i, r in enumerate(not_found_list):
                with cols[i % 3]:
                    st.image(r['img'], caption=f"No.{r['no']}")
                    if st.button("✅ 追加", key=f"add_{r['id']}"):
                        st.session_state.manual_added_ids.add(r['id'])
                        st.session_state.exclude_ids.discard(r['id'])
                        st.rerun()
