from dataclasses import dataclass

@dataclass(frozen=True)
class Principal:
    
    subject: str = "demo-subject"
    tenant: str = "demo-tenant"
    groups: tuple[str, ...] = ("workspace",)
    admin: bool = True
    

def get_principal() -> Principal:
    
    return Principal()