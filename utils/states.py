from aiogram.fsm.state import State, StatesGroup
# =========================
# FSM STATES
# =========================
class ProfileEdit(StatesGroup):
    full_name = State()
