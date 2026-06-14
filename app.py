import uuid
from dataclasses import dataclass, asdict
from typing import Any, Dict, List, Optional, Tuple, TYPE_CHECKING

# Import streamlit, folium, and streamlit_folium defensively. Some
# environments or static analyzers may report unresolved imports if these
# optional packages aren't installed. Use TYPE_CHECKING to satisfy linters
# while avoiding runtime import errors.
if TYPE_CHECKING:
    # For type checkers only
    import streamlit as st  # type: ignore
    import folium  # type: ignore
    from streamlit_folium import st_folium  # type: ignore
else:
    try:
        import streamlit as st
    except Exception:
        st = None

    try:
        import folium
    except Exception:
        folium = None

    try:
        from streamlit_folium import st_folium
    except Exception:
        st_folium = None


APP_TITLE = "Smart Valet"
APP_VERSION = "prototype"

# A fixed demo center (Hyderabad)
CENTER_LAT = 17.3850
CENTER_LON = 78.4867


VEHICLE_STATUSES = [
    "Vehicle Received",
    "Parking in Progress",
    "Vehicle Parked",
    "Pickup Requested",
    "Vehicle Retrieval Started",
    "Vehicle Coming",
    "Vehicle Delivered",
]


def _now_ts() -> float:
    # Avoid importing datetime to keep this lightweight.
    import time

    return time.time()


def _seeded_mock_locations() -> List[Tuple[float, float]]:
    # Small movement radius around center.
    # (This mimics "parking location" and subsequent GPS movement.)
    return [
        (CENTER_LAT + 0.0000, CENTER_LON + 0.0000),  # pickup/drop
        (CENTER_LAT + 0.0040, CENTER_LON - 0.0020),  # parking
        (CENTER_LAT + 0.0025, CENTER_LON - 0.0010),  # en-route
        (CENTER_LAT + 0.0015, CENTER_LON + 0.0015),
        (CENTER_LAT + 0.0007, CENTER_LON + 0.0028),
    ]


def _fresh_session_state() -> None:
    if "sv" not in st.session_state:
        st.session_state.sv = {}

    sv = st.session_state.sv

    sv.setdefault("booted", True)

    # Auth
    sv.setdefault("role", None)  # "customer" | "valet" | "admin"
    sv.setdefault("phone", None)
    sv.setdefault("otp_verified", False)

    # Demo data
    sv.setdefault("users", {"customer": {}, "valet": {}, "admin": {}})

    # Customer vehicles: {customer_phone: [vehicle, ...]}
    sv.setdefault("vehicles", {})

    # Bookings: booking_id -> booking dict
    sv.setdefault("bookings", {})

    # Valet availability: valet_phone -> {online: bool, zone: str}
    sv.setdefault("valet_registry", {})

    # Booking assignment: booking_id -> valet_phone (or None)
    sv.setdefault("assignments", {})


def _get_sv() -> Dict[str, Any]:
    return st.session_state.sv


def _login_simulator(role: str) -> None:
    """OTP simulator: generates a fixed OTP for demo and verifies."""

    sv = _get_sv()

    st.header(f"Login as {role.replace('_', ' ').title()}")
    phone = st.text_input("Mobile number", value="")

    # In a real app we'd send OTP. Here we generate a predictable one.
    otp_value = "123456"

    col1, col2 = st.columns(2)
    with col1:
        if st.button("Send OTP", type="primary", disabled=not phone.strip()):
            sv["pending_phone"] = phone.strip()
            sv["generated_otp"] = otp_value
            sv["otp_sent_ts"] = _now_ts()
            st.toast("OTP sent (simulated)")

    with col2:
        st.caption("Demo OTP: 123456")

    otp_input = st.text_input("Enter OTP", value="")

    if st.button("Verify & Continue", type="primary", disabled=not (phone.strip() and otp_input.strip())):
        if sv.get("generated_otp") != otp_input.strip():
            st.error("Invalid OTP. (Use 123456 in this prototype)")
            return

        sv["role"] = role
        sv["phone"] = phone.strip()
        sv["otp_verified"] = True

        # Ensure role bucket exists
        sv["users"].setdefault(role, {})
        sv["users"][role][sv["phone"]] = {"phone": sv["phone"], "role": role}

        # Initialize role-specific defaults
        if role == "valet":
            sv["valet_registry"].setdefault(sv["phone"], {"online": True, "zone": "Downtown"})
        if role == "admin":
            sv["valet_registry"].setdefault("_admin", {"online": True, "zone": "HQ"})

        st.rerun()


def _ensure_vehicle_list(customer_phone: str) -> List[Dict[str, Any]]:
    sv = _get_sv()
    sv["vehicles"].setdefault(customer_phone, [])
    return sv["vehicles"][customer_phone]


def _compute_next_status_index(current: List[str], new_status: str) -> int:
    """Return the timeline index we should append for the new status."""
    try:
        idx = VEHICLE_STATUSES.index(new_status)
    except ValueError:
        return len(current)
    return idx


def _create_booking(customer_phone: str, customer_location_label: str, valet_service: str) -> str:
    sv = _get_sv()

    booking_id = str(uuid.uuid4())

    locations = _seeded_mock_locations()
    pickup_lat, pickup_lon = locations[0]
    parking_lat, parking_lon = locations[1]

    # Simulated QR ticket payload
    ticket_payload = f"SV|{booking_id}|{customer_phone}"  # not secure, just demo.

    booking = {
        "booking_id": booking_id,
        "customer_phone": customer_phone,
        "created_ts": _now_ts(),
        "customer_location_label": customer_location_label,
        "valet_service": valet_service,
        "ticket": {
            "payload": ticket_payload,
            "qr_text": ticket_payload,
        },
        "status_timeline": ["Vehicle Received"],
        "current_status": "Vehicle Received",
        "pickup_point": {"lat": pickup_lat, "lon": pickup_lon},
        "parking_point": {"lat": parking_lat, "lon": parking_lon},
        # Vehicle starts near pickup point (mimicking arrival) before valet moves it.
        "vehicle_location": {"lat": pickup_lat + 0.0006, "lon": pickup_lon - 0.0004},
        "estimated_minutes": 18,
        "pickup_requested_at": None,
        "payment": {"paid": False, "amount": None, "method": None},
        "rating": None,
        "feedback": None,
    }

    sv["bookings"][booking_id] = booking
    sv["assignments"][booking_id] = None

    return booking_id


def _update_booking_status(booking_id: str, new_status: str) -> None:
    sv = _get_sv()
    booking = sv["bookings"][booking_id]

    if booking["current_status"] == new_status:
        return

    booking["current_status"] = new_status

    # Append to status timeline, but keep it ordered.
    if new_status not in booking["status_timeline"]:
        booking["status_timeline"].append(new_status)

    # Simulate coordinates movement based on state.
    locs = _seeded_mock_locations()
    pickup_lat, pickup_lon = locs[0]
    parking_lat, parking_lon = locs[1]
    enroute1 = locs[2]
    enroute2 = locs[3]
    coming = locs[4]

    if new_status == "Parking in Progress":
        booking["vehicle_location"] = {"lat": enroute1[0], "lon": enroute1[1]}
        booking["estimated_minutes"] = 14
    elif new_status == "Vehicle Parked":
        booking["vehicle_location"] = {"lat": parking_lat, "lon": parking_lon}
        booking["estimated_minutes"] = 12
    elif new_status == "Pickup Requested":
        booking["pickup_requested_at"] = _now_ts()
        booking["estimated_minutes"] = 9
    elif new_status == "Vehicle Retrieval Started":
        booking["vehicle_location"] = {"lat": enroute2[0], "lon": enroute2[1]}
        booking["estimated_minutes"] = 6
    elif new_status == "Vehicle Coming":
        booking["vehicle_location"] = {"lat": coming[0], "lon": coming[1]}
        booking["estimated_minutes"] = 3
    elif new_status == "Vehicle Delivered":
        booking["vehicle_location"] = {"lat": pickup_lat + 0.0002, "lon": pickup_lon + 0.0002}
        booking["estimated_minutes"] = 0

    sv["bookings"][booking_id] = booking


def _assign_valet(booking_id: str, valet_phone: str) -> None:
    sv = _get_sv()
    sv["assignments"][booking_id] = valet_phone


def _accept_and_scan_qr(valet_phone: str, booking_id: str, scanned_qr: str) -> bool:
    sv = _get_sv()
    booking = sv["bookings"].get(booking_id)
    if not booking:
        return False

    # Verify QR payload matches booking
    if scanned_qr.strip() != booking["ticket"]["payload"]:
        return False

    # Assignment if not already set
    if sv["assignments"].get(booking_id) is None:
        _assign_valet(booking_id, valet_phone)

    return True


def _map_component(
    title: str,
    vehicle_location: Dict[str, float],
    parking_point: Dict[str, float],
    pickup_point: Dict[str, float],
) -> None:
    m = folium.Map(location=[CENTER_LAT, CENTER_LON], zoom_start=14, control_scale=True)

    # Parking point
    folium.Marker(
        location=[parking_point["lat"], parking_point["lon"]],
        tooltip="Parking Location",
        popup="Vehicle parking",
        icon=folium.Icon(color="blue", icon="parking"),
    ).add_to(m)

    # Pickup point
    folium.Marker(
        location=[pickup_point["lat"], pickup_point["lon"]],
        tooltip="Pickup Zone",
        popup="Customer pickup zone",
        icon=folium.Icon(color="green", icon="flag"),
    ).add_to(m)

    # Vehicle marker
    folium.Marker(
        location=[vehicle_location["lat"], vehicle_location["lon"]],
        tooltip="Vehicle",
        popup="Live vehicle position",
        icon=folium.Icon(color="red", icon="car"),
    ).add_to(m)

    st.subheader(title)
    st_folium(m, width=None, height=420)


def _status_timeline(statuses: List[str], current_status: str) -> None:
    # Visual-ish timeline using text + icons.
    st.subheader("Status timeline")

    current_idx = VEHICLE_STATUSES.index(current_status)
    for idx, s in enumerate(VEHICLE_STATUSES):
        dot_color = "#22c55e" if idx <= current_idx else "#d1d5db"
        prefix = "✅" if idx < current_idx else ("🔵" if idx == current_idx else "⚪")
        st.markdown(f"<div style='display:flex;gap:10px;align-items:center'>"
                    f"<span style='font-size:18px'>{prefix}</span>"
                    f"<span style='font-weight:700'>{s}</span>"
                    f"</div>", unsafe_allow_html=True)


def customer_dashboard() -> None:
    sv = _get_sv()
    customer_phone = sv["phone"]

    st.title(APP_TITLE)

    # Vehicle management
    st.sidebar.header("My Vehicles")
    vehicles = _ensure_vehicle_list(customer_phone)

    if not vehicles:
        st.sidebar.info("Add a vehicle to enable valet requests.")

    vehicle_options = [f"{i+1}. {v['model']} ({v['color']})" for i, v in enumerate(vehicles)]
    selected_vehicle_idx = 0
    if vehicles:
        selected_vehicle_idx = st.sidebar.selectbox(
            "Select active vehicle",
            options=list(range(len(vehicles))),
            format_func=lambda i: vehicle_options[i],
            index=0,
        )

    with st.sidebar.expander("Add vehicle"):
        colA, colB = st.columns(2)
        with colA:
            v_number = st.text_input("Vehicle number", value="")
        with colB:
            v_model = st.text_input("Model", value="")
        v_color = st.text_input("Color", value="")
        v_image = st.file_uploader("Vehicle image (optional)", type=["png", "jpg", "jpeg"])

        if st.button("Add vehicle", disabled=not (v_number.strip() and v_model.strip() and v_color.strip())):
            vehicles.append(
                {
                    "number": v_number.strip(),
                    "model": v_model.strip(),
                    "color": v_color.strip(),
                    "image_name": getattr(v_image, "name", None),
                }
            )
            sv["vehicles"][customer_phone] = vehicles
            st.toast("Vehicle added")
            st.rerun()

    # Booking list / create booking
    my_bookings = [b for b in sv["bookings"].values() if b["customer_phone"] == customer_phone]
    my_bookings.sort(key=lambda x: x["created_ts"], reverse=True)

    tab1, tab2, tab3 = st.tabs(["Request Valet", "Live Tracking", "History & Payment"])

    with tab1:
        st.subheader("Request Valet Service")

        if not vehicles:
            st.warning("Add at least one vehicle first.")
        else:
            loc_label = st.text_input("Current location (place name)", value="Mall / Hotel Entrance")
            valet_service = st.selectbox(
                "Select valet service",
                options=["Standard Valet", "Fast Pickup", "Premium Park & Retrieve"],
                index=0,
            )

            active_booking_id = None
            if my_bookings:
                active_booking_id = my_bookings[0]["booking_id"]

            if st.button("Create booking & Generate QR Ticket", type="primary"):
                if selected_vehicle_idx is None:
                    st.error("Select a vehicle")
                    return

                booking_id = _create_booking(customer_phone, loc_label, valet_service)
                st.success("Valet ticket created")
                st.rerun()

            st.divider()
            if active_booking_id:
                booking = sv["bookings"][active_booking_id]
                st.markdown("### Your Digital Valet Ticket (QR simulated)")
                st.code(booking["ticket"]["qr_text"])

                qr_text = booking["ticket"]["qr_text"]
                st.caption("QR scanning is simulated by copy/paste of this ticket payload.")

                colx, coly = st.columns(2)
                with colx:
                    st.markdown("#### Ticket")
                    st.write("(QR would be rendered here in a real mobile app)")
                with coly:
                    st.markdown("#### Status")
                    st.write(booking["current_status"])

    with tab2:
        st.subheader("Track your vehicle")
        if not my_bookings:
            st.info("No bookings yet.")
        else:
            booking = my_bookings[0]
            _status_timeline(booking["status_timeline"], booking["current_status"])

            col1, col2 = st.columns(2)
            with col1:
                st.metric("ETA", f"{booking['estimated_minutes']} min")
            with col2:
                st.caption("Real-time updates are simulated via session_state")

            _map_component(
                "Live Vehicle Tracking (mock GPS)",
                booking["vehicle_location"],
                booking["parking_point"],
                booking["pickup_point"],
            )

            st.divider()
            st.subheader("Request vehicle pickup")
            # Allow pickup only after parked
            can_request = booking["current_status"] in ["Vehicle Parked"]
            if booking["current_status"] == "Vehicle Parked":
                minutes_choice = st.slider("Request time (10–20 minutes before leaving)", 10, 20, 15)
                if st.button("Request My Car", type="primary", disabled=not can_request):
                    _update_booking_status(booking["booking_id"], "Pickup Requested")
                    st.toast(f"Pickup requested ~{minutes_choice} minutes before leaving")
                    st.rerun()
            else:
                st.info("Pickup request becomes available after the vehicle is parked.")

    with tab3:
        st.subheader("Booking history")
        if not my_bookings:
            st.info("No booking history.")
            return

        selected_id = st.selectbox(
            "Select booking",
            options=[b["booking_id"] for b in my_bookings],
            format_func=lambda bid: bid[:8],
            index=0,
        )
        booking = sv["bookings"][selected_id]
        st.write(f"Status: {booking['current_status']}")

        # Payment + feedback (demo)
        if booking["current_status"] == "Vehicle Delivered":
            st.success("Vehicle delivered")

            if not booking["payment"]["paid"]:
                pay_col1, pay_col2 = st.columns(2)
                with pay_col1:
                    if st.button("Pay now (simulated)", type="primary"):
                        booking["payment"] = {
                            "paid": True,
                            "amount": 129,
                            "method": "UPI",
                        }
                        st.toast("Payment successful")
                with pay_col2:
                    st.write("Estimated total: ₹129")

            if booking["payment"]["paid"]:
                fb = st.text_area("Leave feedback", value=booking.get("feedback") or "")
                rating = st.slider("Rating", 1, 5, int(booking.get("rating") or 5))
                if st.button("Submit feedback"):
                    booking["rating"] = rating
                    booking["feedback"] = fb
                    st.toast("Thanks for your feedback")
                    sv["bookings"][selected_id] = booking
                    st.rerun()
        else:
            st.caption("Payment and feedback unlock after delivery.")


def valet_dashboard() -> None:
    sv = _get_sv()
    valet_phone = sv["phone"]

    st.title(APP_TITLE)

    # Ensure valet is registered
    sv["valet_registry"].setdefault(valet_phone, {"online": True, "zone": "Downtown"})

    # Online toggle
    with st.sidebar:
        st.header("Valet Partner")
        online = st.toggle("Online availability", value=sv["valet_registry"][valet_phone]["online"])
        sv["valet_registry"][valet_phone]["online"] = online
        sv["valet_registry"][valet_phone]["zone"] = st.text_input("Zone (demo)", value=sv["valet_registry"][valet_phone]["zone"])

        st.divider()
        st.caption("QR scanning is simulated: paste the ticket payload")

    assigned = []
    unassigned = []
    for b_id, b in sv["bookings"].items():
        assigned_valet = sv["assignments"].get(b_id)
        if assigned_valet == valet_phone:
            assigned.append((b_id, b))
        elif assigned_valet is None and online:
            # nearby simulation: treat all as nearby
            unassigned.append((b_id, b))

    assigned.sort(key=lambda x: x[1]["created_ts"], reverse=True)
    unassigned.sort(key=lambda x: x[1]["created_ts"], reverse=True)

    tabA, tabB = st.tabs(["Nearby Requests", "Active Booking"])

    with tabA:
        st.subheader("Nearby valet requests")
        if not unassigned:
            st.info("No nearby unassigned requests right now.")
        else:
            b_id, booking = unassigned[0]
            st.markdown(f"**Ticket:** {b_id[:8]}")
            st.write(f"Customer: {booking['customer_phone']}")
            st.write(f"Location: {booking['customer_location_label']}")
            st.write(f"Service: {booking['valet_service']}")
            st.write(f"Current status: {booking['current_status']}")

            st.divider()
            with st.expander("Scan & accept (simulated)"):
                scanned = st.text_input("Paste QR ticket payload")
                if st.button("Scan QR & Accept", type="primary", disabled=not scanned.strip()):
                    ok = _accept_and_scan_qr(valet_phone, b_id, scanned)
                    if not ok:
                        st.error("QR payload does not match this booking")
                    else:
                        # Move from received -> parking in progress
                        _update_booking_status(b_id, "Parking in Progress")
                        st.success("Booking accepted")
                        st.rerun()

            st.caption("For demo: copy the QR payload from the Customer screen.")

    with tabB:
        st.subheader("Active booking")
        if not assigned:
            st.info("No assigned bookings yet. Accept one from Nearby Requests.")
        else:
            sel_id = st.selectbox(
                "Select active booking",
                options=[bid for bid, _ in assigned],
                format_func=lambda bid: bid[:8],
                index=0,
            )
            booking = sv["bookings"][sel_id]

            st.markdown(f"### Ticket {sel_id[:8]}")
            st.write(f"Customer: {booking['customer_phone']}")
            st.write(f"Vehicle location (live): {booking['vehicle_location']['lat']:.5f}, {booking['vehicle_location']['lon']:.5f}")
            st.write(f"Pickup zone: {booking['pickup_point']['lat']:.4f}, {booking['pickup_point']['lon']:.4f}")

            _map_component(
                "Valet View (mock GPS)",
                booking["vehicle_location"],
                booking["parking_point"],
                booking["pickup_point"],
            )

            st.divider()
            st.subheader("Update vehicle status")

            # Status controls driven by current status.
            current = booking["current_status"]
            next_map = {
                "Vehicle Received": "Parking in Progress",
                "Parking in Progress": "Vehicle Parked",
                "Vehicle Parked": "Vehicle Parked",  # wait for pickup request
                "Pickup Requested": "Vehicle Retrieval Started",
                "Vehicle Retrieval Started": "Vehicle Coming",
                "Vehicle Coming": "Vehicle Delivered",
                "Vehicle Delivered": "Vehicle Delivered",
            }

            if current == "Vehicle Parked":
                st.info("Waiting for customer pickup request (triggered on Customer screen).")

            if current in next_map and next_map[current] != current:
                if st.button(f"Advance to: {next_map[current]}", type="primary"):
                    _update_booking_status(sel_id, next_map[current])
                    st.toast("Status updated")
                    st.rerun()

            if current == "Pickup Requested":
                st.success("Pickup requested — retrieve vehicle")


def admin_dashboard() -> None:
    sv = _get_sv()
    st.title(APP_TITLE)

    with st.sidebar:
        st.header("Business Admin")
        st.caption("Manage valet operations across locations (demo)")
        # mock availability control (global)
        global_online = st.toggle("Enable valet operations (demo)", value=True)
        st.session_state.sv["global_online"] = global_online

    bookings = list(sv["bookings"].values())
    active = [b for b in bookings if b["current_status"] != "Vehicle Delivered"]

    st.subheader("Active vehicles")
    st.write(f"Total bookings: {len(bookings)}")
    st.write(f"Active bookings: {len(active)}")

    # status counts
    counts: Dict[str, int] = {s: 0 for s in VEHICLE_STATUSES}
    for b in bookings:
        counts[b["current_status"]] = counts.get(b["current_status"], 0) + 1

    cols = st.columns(7)
    for i, s in enumerate(VEHICLE_STATUSES[:7]):
        with cols[i]:
            st.metric(s.split(" ")[0], counts.get(s, 0))

    tab1, tab2 = st.tabs(["Manage Availability", "Track Requests"])

    with tab1:
        st.subheader("Valet availability")
        valet_registry = sv["valet_registry"]
        # show only valet partners
        valet_partners = {k: v for k, v in valet_registry.items() if k != "_admin"}
        if not valet_partners:
            st.info("No valet partners logged in yet.")
        else:
            for vp, meta in valet_partners.items():
                st.write(f"Valet: {vp} | Online: {meta['online']} | Zone: {meta['zone']}")

    with tab2:
        st.subheader("Customer requests")
        if not bookings:
            st.info("No requests yet.")
        else:
            for b in sorted(bookings, key=lambda x: x["created_ts"], reverse=True):
                assigned_valet = sv["assignments"].get(b["booking_id"])
                with st.container():
                    st.write(f"**Ticket** {b['booking_id'][:8]}")
                    st.write(f"Customer: {b['customer_phone']} | Location: {b['customer_location_label']}")
                    st.write(f"Service: {b['valet_service']} | Valet: {assigned_valet or 'Not assigned'}")
                    st.write(f"Status: {b['current_status']} | ETA: {b['estimated_minutes']} min")
                    st.caption(f"Created: {int(b['created_ts'])}")


def role_entry_screen() -> None:
    st.set_page_config(page_title=APP_TITLE, layout="wide")
    st.title(APP_TITLE)
    st.caption("Valet parking, delivery-style tracking. (Prototype simulation with session_state + folium)")

    st.divider()

    st.subheader("Choose login type")
    role = st.radio(
        "Role",
        options=["Customer", "Valet Partner", "Business Admin"],
        index=0,
        horizontal=True,
    )

    role_key = {
        "Customer": "customer",
        "Valet Partner": "valet",
        "Business Admin": "admin",
    }[role]

    st.warning("OTP authentication is simulated. Demo OTP: 123456")

    _fresh_session_state()

    if "pending_role" not in st.session_state.sv:
        st.session_state.sv["pending_role"] = role_key

    # Keep the entry experience separated: no in-app role switching.
    st.session_state.sv["pending_role"] = role_key

    if st.button("Continue", type="primary"):
        st.session_state.sv["otp_verified"] = False
        st.session_state.sv["role"] = role_key
        st.rerun()

    if not st.session_state.sv.get("otp_verified"):
        _login_simulator(st.session_state.sv.get("pending_role") or role_key)
    else:
        st.session_state.sv["role"] = st.session_state.sv.get("pending_role") or role_key



def main_app() -> None:
    _fresh_session_state()

    sv = _get_sv()
    if not sv.get("otp_verified"):
        role_entry_screen()
        return

    role = sv.get("role")
    if role == "customer":
        customer_dashboard()
    elif role == "valet":
        valet_dashboard()
    elif role == "admin":
        admin_dashboard()
    else:
        st.error("Unknown role")

    with st.sidebar:
        st.divider()
        if st.button("Reset prototype"):
            st.session_state.clear()
            st.rerun()


if __name__ == "__main__":
    main_app()

