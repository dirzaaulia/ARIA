# Expose local A.R.I.A. Control Center securely over your private Tailscale HTTPS domain.
# Note: Only devices logged into your Tailscale tailnet can reach this URL.
tailscale serve --bg --https=443 http://127.0.0.1:3000
tailscale serve status
