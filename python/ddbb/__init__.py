"""ddbb -- the MCP wire client of the PDB engine.

One promise only: what the server can do is called from Python with the same
honesty as the wire -- no invented answers, no masked errors. The server is a
separate process speaking JSON-RPC 2.0, one object per line; here there is the
bridge, and nothing else.

    from ddbb import Cliente
    with Cliente(modo="small") as c:
        c.tool("remember", key="nota/prova", value="ciao")
        print(c.tool("search", query="prova"))

The binary is looked up in DDBB_BIN, then in the PATH, then in the release
cache; if it is missing, the error says where to get it instead of pretending.
"""

from .binario import VERSIONE, ErroreBinario, trova_binario
from .cliente import Cliente, ErroreTool

__all__ = ["Cliente", "ErroreTool", "VERSIONE", "trova_binario",
           "ErroreBinario"]
__version__ = VERSIONE
