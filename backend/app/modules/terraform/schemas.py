from pydantic import BaseModel


class CodeFile(BaseModel):
    path: str
    content: str
    # one of the blocks CloudPilot uses for everybody, not written for this application
    shared: bool = False


class CodeRead(BaseModel):
    """The infrastructure as a folder of OpenTofu code that runs without CloudPilot."""

    name: str
    files: list[CodeFile]
