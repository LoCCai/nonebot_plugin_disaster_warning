"""Message objects used by the existing formatters and push pipeline."""
from dataclasses import dataclass, field


@dataclass
class Plain:
    text: str


@dataclass
class Image:
    url: str = ""
    path: str = ""
    base64: str = ""

    @classmethod
    def fromBase64(cls, data):
        return cls(base64=data)

    @classmethod
    def fromFileSystem(cls, path):
        return cls(path=str(path))

    @classmethod
    def fromURL(cls, url):
        return cls(url=url)


@dataclass
class Reply:
    id: str
    message_str: str = ""


@dataclass
class Node:
    uin: str
    name: str
    content: list


@dataclass
class Nodes:
    nodes: list[Node]


@dataclass
class MessageChain:
    chain: list = field(default_factory=list)
