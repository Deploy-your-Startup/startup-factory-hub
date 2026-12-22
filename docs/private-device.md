# Personal ChatGPT check on a private server

In the Hub's model settings choose **Continue with ChatGPT**, copy the code and
follow the link to OpenAI. Confirm only a code you requested. Return to the Hub
to see **ChatGPT verified**. Disconnect deletes the temporary Codex directory.
Closing the dialog allows you to return during the check. A pending attempt
expires after 800 seconds. Verified access is cleared after five minutes.
No model request is sent. The order provider stays unchanged.

## Deployment boundary

This optional pilot requires a dedicated, single-owner server with private
transport. Keep the existing provider and browser login routes blocked in
managed mode. Those routes run Windmill scripts. The check must never put
a device code or login response into the job queue or results.

* Set `FACTORY_PRIVATE_CREDENTIALS=1` on the UI. Without a configured service
  it explains that access is managed on the server. Local Docker is unchanged.
* Run `scripts/device-session.py` with the Hub Python package on PYTHONPATH and
  Codex on PATH. Use a disposable, unprivileged pod with no service account,
  no persistent mounts and an enforced lifetime. Set HOME and FACTORY_DATA to
  private memory-backed storage. DEVICE_KEY_FILE holds a unique random 32-byte
  key encoded as lowercase hex. The listener defaults to loopback port 9481.
  For separate pods set DEVICE_BIND to the pod interface and restrict ingress
  to the UI only. Limit outbound HTTPS to the required OpenAI destinations.
  Never grant workers or runners access. Disable request and response logging.
* Mount a private JSON file outside the static directory of the UI and set
  FACTORY_DEVICE_FILE to its path. It contains `endpoint` (fixed service origin
  on a trusted private network), `key` (the same random key) and `owner`
  (lowercase SHA-256 hex of the high-entropy UI bearer token without whitespace).
  This is a separate access grant. Remove it when revoking that token and
  recreate the configuration when rotating the token. Never share the UI token.
* Tear down the device service, network rules and access grant together. The
  service verifies accounts only. It cannot run prompts, register a provider
  or forward credentials to Windmill.
