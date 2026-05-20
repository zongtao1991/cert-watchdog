"""支持 python -m cert_watchdog 调用。"""

from .main import main
import sys

sys.exit(main())
