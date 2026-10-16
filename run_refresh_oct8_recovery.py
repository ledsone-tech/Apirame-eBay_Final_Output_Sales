"""Run the EFOS full refresh with DATABASE_URL pointed at the up-to-date order_management_copy host
provided in Downloads/temp_user new-Server.py — for THIS run only. The scheduled task and the stored user
environment are not changed. The password is read at runtime and never printed."""
import os, re, subprocess, sys
from urllib.parse import quote

src = open(r"C:\Users\LED 222\Downloads\temp_user new-Server.py", encoding="utf-8").read()
cfg = dict(re.findall(r'"(host|port|dbname|user|password)":\s*os\.getenv\("[A-Z]+",\s*"([^"]*)"\)', src))
assert set(cfg) == {"host", "port", "dbname", "user", "password"}
env = dict(os.environ)
env["DATABASE_URL"] = (f"postgresql://{quote(cfg['user'])}:{quote(cfg['password'])}"
                       f"@{cfg['host']}:{cfg['port']}/{cfg['dbname']}")
env["PYTHONIOENCODING"] = "utf-8"
rc = subprocess.call([sys.executable, "run_refresh.py"], cwd=r"C:\Users\LED 222\eBay_Final_Output_Sales", env=env)
sys.exit(rc)
