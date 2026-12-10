#!/usr/bin/env python3
import os
import sys

print("x-access-token" if "username" in sys.argv[1].lower() else os.environ["FACTORY_GIT_TOKEN"])
