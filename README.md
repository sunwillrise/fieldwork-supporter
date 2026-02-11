# 🌍 Fieldwork Supporter

Fieldwork Supporter is a Streamlit-based application designed to assist field researchers in identifying potential observation sites using road network data, Google Street View imagery, and AI-based image screening.

This tool helps automate pre-field reconnaissance by detecting candidate field observation points along road networks.

---

## ✨ Features

### 🗺️ Road Network Sampling

- Extracts road network data using OpenStreetMap (Overpass API)
- Generates sampling points along roads at user-defined intervals
- Snaps sampling points to actual road geometry using Google Roads API

### 📷 Street View Integration

- Retrieves Google Street View panoramas automatically
- Adjusts camera direction based on road bearing

### 🤖 AI-based Image Screening

- Uses Google Gemini (Vertex AI) to detect user-defined targets
- Allows manual addition and exclusion of locations

### 📦 Export Options

- PDF report
- CSV dataset
- KML (Google Earth / GIS)
- ZIP archive of images

---

## 🧪 Example Use Cases

- Geological outcrop reconnaissance
- Environmental hazard mapping
- Infrastructure or land-use survey planning
- Preliminary site selection for field campaigns

---

## ⚙️ Requirements

- Python 3.9 or higher
- Google Cloud Platform account
- Internet connection

### Required Google APIs

- Street View Static API
- Roads API
- Vertex AI (Gemini)

---

## 📦 Installation

### 1. Clone the repository

```bash
git clone https://github.com/YOUR_USERNAME/fieldwork-supporter.git
cd fieldwork-supporter
```

---

### 2. Install dependencies

```bash
pip install -r requirements.txt
```

---

### 3. Configure environment variables

Create a `.env` file in the project root directory.

```
MAPS_API_KEY=YOUR_GOOGLE_MAPS_API_KEY
PROJECT_ID=YOUR_GCP_PROJECT_ID
```

---

## 🚀 Running the Application

```bash
streamlit run main.py
```

---

## 🧭 How to Use

### Step 1: Define Survey Area

1. Open the first tab
2. Adjust the map to your survey area
3. Do not tick "小規模道路（生活道路などを含む）" unless you are scanning very small area
4. Click **"撮影地点をスキャン"**

---

### Step 2: Run AI Screening

1. Enter a target description
2. Click **"AI探索を開始"**
3. Review detected candidate locations (You can remove or add targets)

---

### Step 3: Export Results

Users can export both target locations and non-target locations.

---

## 📊 Workflow Overview

```
OpenStreetMap
      ↓
Road Sampling
      ↓
SnapToRoads API
      ↓
Street View Retrieval
      ↓
AI Image Screening
      ↓
Export Results
```

---

## ⚠️ Usage Notes

### Overpass API Usage

This tool uses public Overpass API servers.
Please avoid scanning excessively large areas to prevent server overload.

---

### Google API Costs

Google APIs used in this application may incur usage charges depending on request volume.

---

## 🛠️ Technology Stack

- Streamlit
- Folium / Leaflet
- OpenStreetMap Overpass API
- Google Maps Platform APIs
- Vertex AI (Gemini)
- Python concurrent processing

---

## 📁 Project Structure

```
.
├── main.py
├── requirements.txt
├── README.md
└── .env (not included)
```

---
