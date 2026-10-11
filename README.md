# FixPi

Local Raspberry Pi network diagnosis and recovery after moving or cloning an SD card. Runs without SSH, internet or an LLM. `fixos` owns command execution; this package adds Pi network policy and adapters.

C2004 integration: **DevTools → Sieć RPi · autonaprawa**, `/connect-devtools-network`. The backend calls the host service through a Unix socket. It never repairs a container's interfaces.

```sh
fixpi network diagnose
fixpi network diagnose --local
fixpi network plan --interface eth0
fixpi network apply PLAN_UUID
fixpi network status PLAN_UUID
fixpi network rollback PLAN_UUID
fixpi schema
fixpi-mcp
```

Install a release on the RPi host before using the GUI, CLI client or MCP client. [Installation, contracts, verification and recovery limits](docs/information/network-recovery.md).

The existing `pyfunc/fixpi` tool provides remote SSH/LLM diagnostics. This host-local service uses the `semcod-fixpi` distribution and `fixpi` import/CLI namespace; install it in its dedicated venv rather than alongside that existing package.

```sh
python3 -m pytest -q
sh scripts/build-offline-bundle.sh /absolute/private/rpi5-bundle 313
# Copy the bundle onto the Pi, then on the Pi only:
sudo sh /absolute/rpi5-bundle/install-local.sh /absolute/rpi5-bundle pi
```

Source ticket: [PLF-3007 / C2004 #475](https://github.com/maskservice/c2004/issues/475). Local source and tests do not establish RPi deployment or independent publication.

## License

Apache-2.0
