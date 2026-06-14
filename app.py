import streamlit as st
import folium
from streamlit_folium import st_folium


HYDERABAD_LAT = 17.3850
HYDERABAD_LON = 78.4867


def main() -> None:
    st.set_page_config(page_title="Hyderabad Map", layout="wide")

    st.title("Hyderabad Location Map")

    # Input field for a location name (not used for marker placement per requirement)
    location_name = st.text_input("Location name", value="Hyderabad")

    # Build interactive Folium map centered on Hyderabad
    m = folium.Map(
        location=[HYDERABAD_LAT, HYDERABAD_LON],
        zoom_start=12,
        control_scale=True,
    )

    # Marker pinned at Hyderabad
    folium.Marker(
        location=[HYDERABAD_LAT, HYDERABAD_LON],
        tooltip="Pinned location",
        popup=f"{location_name} (marker at Hyderabad)",
        icon=folium.Icon(color="red", icon="map-marker"),
    ).add_to(m)

    st_folium(m, width=None, height=520)


if __name__ == "__main__":
    main()

