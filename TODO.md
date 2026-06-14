# Smart Valet prototype - TODO

- [ ] Replace `app.py` with full Smart Valet Streamlit prototype
- [ ] Implement entry screen: role selection (Customer / Valet Partner / Business Admin) + OTP login
- [ ] Customer: vehicle management + create booking + generate QR ticket (simulated) + status timeline + folium live tracking (mock GPS) + pickup request + payment + rating
- [ ] Valet Partner: assigned bookings list + QR scan (simulated) + accept booking + update statuses + update mock coordinates + pickup request handling
- [ ] Business Admin: monitor active bookings/vehicles + manage valet availability (mock) + parking/status activity
- [ ] Ensure all status/timeline/map updates are driven by `st.session_state` so changes in one view reflect in the other
- [ ] Update `README.md` with run instructions
- [ ] Quick manual test plan
  - [ ] Customer creates booking and sees QR + initial timeline
  - [ ] Valet accepts + scans QR and progresses statuses; customer map updates
  - [ ] Customer requests pickup; valet retrieves; final delivered + payment/rating

