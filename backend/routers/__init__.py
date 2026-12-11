from fastapi import APIRouter

from . import generation, prompts

router = APIRouter()
router.include_router(generation.router)
router.include_router(prompts.router)
