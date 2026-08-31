I want to build a local-first personal technical curiosity assistant from scratch.

I already have Ollama installed and have a Qwen model available locally. The application should use Ollama for all LLM functionality in the MVP. Do not use a paid API.

The two core features are:

## 1. Brain Dump

I want a frictionless way to dump arbitrary thoughts such as:

- project ideas
- technologies I want to learn
- research questions
- things I am curious about
- ideas for future projects
- interesting concepts I encounter
- random connections between topics

Example:
"
Way back archives
Internet archiving in general
How does escaping paywalls work?
"

"
I just started a substack! I need to get back into writing. Need to figure out consistent writing schedule? How to promote?
"
The agent should analyze the brain dump and determine whether it:

- represents a new project idea
- updates an existing project proposal
- represents a learning/research interest
- should result in a reading recommendation
- should be periodic task/commitment
- belongs to multiple categories

The agent should subsequently assign each project or time commitment a priority and whether it is currently active or for future. Project ideas/brain dumps should also be connected to each other. For example if I propose a bunch of different ideas for ios apps of video games, but I clearly only have bandwidth for one, create a skill progression pathway of projects dependent on each other.

The important behavior is also that it should LOOK FOR EXISTING RELATED PROJECTS before creating a new one.

If an existing project is relevant, update that project rather than creating a duplicate.

### Project proposals

A project proposal is a living document, not a task list.

It should contain:

- title
- description
- motivation
- current status
- topics
- technologies
- related projects
- related resources
- ideas / potential directions
- chronological timeline

The timeline should record meaningful changes such as:

- project created
- new direction added
- related concept discovered
- resource associated
- project description changed

Example:

Aug 30:
"Idea: build FPGA-based exchange simulator"

Sep 2:
"Added matching-engine component"

Sep 5:
"Found paper on hardware acceleration of matching engines"

The LLM should be able to update these proposals based on future brain dumps.

## 2. Technical Reading Library

I want to save technical resources such as:

- research papers
- articles
- documentation
- books
- technical blog posts
- YouTube videos
- GitHub repositories

For each resource, store at minimum:

- title
- URL
- resource type
- description
- topics
- related projects
- reading status
- date added
- notes

I should be able to give the application a URL and have the system extract whatever metadata it can.
I also want to ask things like:
"Give me something interesting to read."
"What should I read about FPGA networking?"
"Give me something related to my current projects but more theoretical."
The system should search my existing reading library first and recommend relevant resources from it.

## Agent behavior

The LLM should NOT directly manipulate the database or generate SQL.
Implement explicit application tools/functions such as:

- search_projects
- get_project
- create_project
- update_project
- append_project_timeline
- search_resources
- get_resource
- add_resource
- update_resource
- recommend_resources

The agent should use these tools to reason over and modify structured application state.
Use structured outputs / JSON schemas wherever appropriate.

## MVP interface

Do NOT build a web application.
Build a simple CLI that allows me to do things like:
brain "I want to learn more about eBPF networking"
brain "Maybe I could use my FPGA board to build an order book"
add-resource "https://example.com/paper"
read "Give me something interesting to read"
read "Something related to FPGA networking"
projects
project "FPGA Exchange Simulator"
resources
The CLI should feel conversational and frictionless.
Allow for convineint multi line brain dumps

## Technology

Use:

- Python
- SQLite
- Ollama
- Qwen
- SQLAlchemy
- Pydantic

Keep the architecture modular.
Create an LLM provider abstraction even though Ollama is the only provider initially. I want to be able to add another provider later without rewriting the agent.

Do not add:

- React
- FastAPI
- PostgreSQL
- Redis
- Celery
- Neo4j
- Kubernetes
- authentication
- vector databases
- external paid APIs
  unless there is a compelling reason that cannot be avoided for the MVP.
  Start with simple SQLite queries/full-text search. We can add embeddings and semantic search later.

## Development instructions

Before implementing, briefly inspect the empty repository and propose the directory structure and core data model.
Then implement the MVP.
Keep the code easy to understand and modify. Favor straightforward code over elaborate agent frameworks.
Write tests for the core database operations and agent/tool behavior.
Create a README explaining:

- architecture
- setup
- how to configure the Ollama model
- how to run the CLI
- example commands
  The end result should be a working local application that I can immediately start dumping ideas and reading materials into.
