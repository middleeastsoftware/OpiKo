import click


@click.group()
@click.version_option()
def cli() -> None:
    """OpiKo — Modular RAG system."""


@cli.group()
def ingest() -> None:
    """Document ingestion commands."""


@ingest.command()
def run() -> None:
    """Run the ingestion pipeline."""
    click.echo("Ingestion pipeline not yet implemented.")


@ingest.command()
def status() -> None:
    """Show ingestion status."""
    click.echo("Ingestion status not yet implemented.")


@ingest.command()
def reset() -> None:
    """Reset ingestion state."""
    click.echo("Ingestion state reset not yet implemented.")
