"""«Гид владельца»: числа из текущих настроек. Только владелец и админы."""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.deps import get_current_user
from app.db.session import get_db
from app.models.user import User
from app.services import owner_guide
from app.services.roles import is_admin, is_platform_owner

router = APIRouter(prefix="/owner-guide", tags=["owner-guide"])


@router.get("")
async def guide_facts(user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Текущие значения настроек для текста гида, без адресов кошельков."""
    if not (is_platform_owner(user) or is_admin(user)):
        raise HTTPException(status_code=403, detail="Гид доступен только владельцу и админам")
    return await owner_guide.facts(db)
