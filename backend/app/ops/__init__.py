"""The operations console's API (ADR-057): a process of its own, for CloudPilot's staff. It shares
the domain's models and rules with the customers' API, and nothing else: other people, other
sessions, other routes, and a database role that cannot read secrets or approve anything."""
