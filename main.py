import random
from fastmcp import FastMCP

# Create FastMCP Server instance

mcp = FastMCP(name = "My FastMCP Server")

@mcp.tool
def roll_dice(sides: int = 6) -> int:
    """Roll a dice with the given number of sides."""
    return random.randint(1, sides)

@mcp.tool
def greet(name: str) -> str:
    """Greet the user with their name."""
    return f"Hello, {name}!"

if __name__ == "__main__":
    # Start the FastMCP server
    mcp.run()