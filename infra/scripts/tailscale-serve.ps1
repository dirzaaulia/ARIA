# Expose local A.R.I.A. Control Center securely over your private Tailscale HTTPS domain.
# Note: Only devices logged into your Tailscale tailnet can reach this URL.
# Remember to set ARIA_API_TOKEN in apps/api/.env for remote Bearer authentication.
tailscale serve --bg --https=443 http://127.0.0.1:3000
tailscale serve --bg --https=443 --set-path=/api http://127.0.0.1:8765/api
tailscale serve status
