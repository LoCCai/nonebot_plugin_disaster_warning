"""Retain command metadata on the upstream handlers for NoneBot and PicMenu."""


def command(name, alias=()):
    def register(handler):
        handler.command_name = name
        handler.command_aliases = set(alias)
        return handler

    return register


def catalog(cls):
    return [handler for handler in vars(cls).values() if hasattr(handler, "command_name")]
