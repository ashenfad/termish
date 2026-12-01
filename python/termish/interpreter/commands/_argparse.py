"""Shared argument parser for terminal commands."""

import argparse
import re

from termish.errors import TerminalError

_INVALID_VALUE = re.compile(r"argument ([^/:]+)(?:/[^:]*)?: invalid \w+ value: (.*)")


class CommandArgParser(argparse.ArgumentParser):
    """ArgumentParser that raises TerminalError instead of exiting, its
    messages worded as GNU's are rather than as argparse's."""

    def error(self, message):
        if message.startswith("the following arguments are required"):
            message = "missing operand"
        elif m := _INVALID_VALUE.match(message):
            message = f"invalid value for {m.group(1)}: {m.group(2)}"
        raise TerminalError(f"{self.prog}: {message}")

    def exit(self, status=0, message=None):
        if status != 0:
            raise TerminalError(message or "Argument parsing failed")
