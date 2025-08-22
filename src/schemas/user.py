from pydantic import BaseModel, EmailStr, Field


class UserInDB(BaseModel):
    id: str = Field(..., description="User ID")
    email: EmailStr = Field(..., description="User email")
    full_name: str = Field(..., description="Full name")
    role: str = Field(..., description="Role (doctor|pharmacist)")
    hashed_password: str = Field(..., description="Password hash")
