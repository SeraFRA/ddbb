"""ddbb — il client del filo MCP del motore PDB.

Una sola promessa: quello che il server sa fare si chiama da Python con
la stessa onesta' del filo — niente risposte inventate, niente errori
mascherati. Il server e' un processo separato che parla JSON-RPC 2.0,
un oggetto per riga; qui c'e' il ponte, e nient'altro.

    from ddbb import Cliente
    with Cliente(modo="small") as c:
        c.tool("ricorda", chiave="nota/prova", valore="ciao")
        print(c.tool("cerca", query="prova"))

Il binario si cerca in DDBB_BIN, poi nel PATH, poi nella cache del
rilascio; se manca, l'errore dice dove prenderlo invece di fingere.
"""

from .binario import VERSIONE, ErroreBinario, trova_binario
from .cliente import Cliente, ErroreTool

__all__ = ["Cliente", "ErroreTool", "VERSIONE", "trova_binario",
           "ErroreBinario"]
__version__ = VERSIONE
