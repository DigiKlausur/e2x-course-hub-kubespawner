# e2x-course-hub-kubespawner

[![License: MIT](https://img.shields.io/badge/License-MIT-yellow.svg)](https://opensource.org/licenses/MIT)
[![Python Version](https://img.shields.io/badge/python-3.10%2B-blue.svg)](https://www.python.org/downloads/)

`e2x-course-hub-kubespawner` is the **Kubernetes infrastructure provider** for [`e2x-course-hub`](https://github.com/Digiklausur/e2x-course-hub). It translates the courses and roles that `e2x-course-hub` says a user is allowed to spawn into concrete [KubeSpawner](https://jupyterhub-kubespawner.readthedocs.io/) profile options: which container image to use, how much CPU/memory to grant, which volumes to mount, and which environment variables to set.

`e2x-course-hub` owns *who* may spawn *what* (courses, terms, roles). This package owns *how* a given role is actually realized on Kubernetes (images, resources, mounts). The two communicate through a small, provider-based contract so that either side can be swapped out independently — e.g. a different LMS could reuse this Kubernetes provider, or `e2x-course-hub` could be paired with a different spawner backend.

```text
┌──────────────────────────┐          ┌──────────────────────────────────┐
│      e2x-course-hub      │          │  e2x-course-hub-kubespawner      │
│                          │          │                                  │
│  Courses, Terms, Roles   │          │  Image / Resource / Mount        │
│  SpawnOfferingProvider  ─┼─────────▶│  catalogs (YAML)                 │
│  (who may spawn what)    │          │  K8sInfrastructureCatalogProvider│
│                          │◀─────────┼─ (what a role gets, in K8s terms)│
└────────────┬─────────────┘          └─────────────────┬────────────────┘
             │                                          │
             │        profile list / pre-spawn hooks    │
             └──────────────────────┬───────────────────┘
                                    ▼
                          ┌───────────────────────┐
                          │  JupyterHub +         │
                          │  KubeSpawner          │
                          └───────────────────────┘
```

* `e2x-course-hub` implements `SpawnOfferingProvider`: given a user, it returns the list of `(course, term, role)` combinations they may spawn.
* This package implements `InfrastructureCatalogProvider` (registered as a plugin entry point) and consumes those offerings to build KubeSpawner's `profile_list`, resolve volume mounts before spawn, and drive the "Your Courses" spawn page.

---

## What does it provide?

* **Catalog schemas & loading** (`e2x_course_hub_kubespawner.schemas`, `.loading`) — Pydantic models and YAML loaders for image families, resource categories, workspace presets, per-role profiles, and volume mounts, plus a top-level `config.yaml` that ties them together.
* **`K8sInfrastructureCatalogProvider`** (`.catalog_provider`) — implements `e2x_course_hub`'s `InfrastructureCatalogProvider` protocol, exposing the catalog (image families, resource categories, workspace presets) so `e2x-course-hub` can render its own choices. Profiles stay inside the spawner.
* **`K8sSpawnerAPI`** (`.spawner_api`) — takes a `SpawnOfferingProvider` (supplied by `e2x-course-hub`) and turns each offering into a KubeSpawner `profile_list` entry, and resolves the concrete image/resources/mounts for a chosen offering at spawn time.
* **JupyterHub hooks** (`.hooks`) — ready-made `Spawner.profile_list` and `Spawner.pre_spawn_hook` callables, plus `configure_autospawn()` for enabling single-course auto-spawn from `jupyterhub_config.py`.
* **Spawn page templates** (`share/e2x_k8s_spawner/templates/`) — a JupyterHub `spawn.html` and a KubeSpawner `form.html` for the "Your Courses" selection page, with support for auto-spawning when a user only has one course.

---

## Installation

This package is not yet published; install it from source alongside `e2x-course-hub`:

```bash
git clone https://github.com/Digiklausur/e2x-course-hub-kubespawner.git
cd e2x-course-hub-kubespawner
pip install -e .
```

It depends on `e2x-course-hub` being installed in the same environment, since it consumes and implements types from `e2x_course_hub.contract`.

---

## Configuration

Configuration is split across a top-level `config.yaml` and the catalog files it points to. Paths inside `config.yaml` may be relative; they are resolved against the directory containing `config.yaml` itself.

### `config.yaml`

```yaml
mount_catalog_file: "mount_catalog.yaml"
image_catalog_file: "image_catalog.yaml"
resource_category_catalog_file: "resource_categories.yaml"
workspace_preset_catalog_file: "workspace_presets.yaml"  # optional

profiles:
  student: "profiles/student.yaml"
  grader: "profiles/grader.yaml"
```

`profiles` is keyed by spawn role (`student`, `grader`, ...) as defined by `e2x_course_hub.contract.SpawnRole`. Each role points to exactly one profile file.

The package reads the path to this file from the `E2X_KUBESPAWNER_CONFIG_FILE` environment variable.

### Image catalog (`image_catalog_file`)

Defines image families, their tags, and which concrete image each spawn role maps to:

```yaml
default_registry: ghcr.io/digiklausur/docker-stacks
default_pull_policy: IfNotPresent
default_family: "datascience"

families:
  datascience:
    display_name: "Datascience Notebook"
    description: "Comes with numpy, scipy, etc."
    default_tag: "2026-07-01"
    images:
      student: datascience-notebook-student
      grader: datascience-notebook-teacher
    tags:
      "2026-07-01": { status: active }
      "2026-04-02": { status: deprecated }
```

### Resource categories (`resource_category_catalog_file`)

Defines the resource choices of every spawn role. A role has one or more categories; each category has options and a default option. The categories are up to you: a typical setup has one `compute` category whose options bundle CPU and memory:

```yaml
student:
  compute:
    display_name: "Compute"
    description: "CPU and memory for the notebook"
    default_option: standard
    options:
      small:
        display_name: "Small"
        description: "0.5 CPU, 1 GB"
        resources: { cpu_guarantee: 0.1, cpu_limit: 0.5, mem_guarantee: 512M, mem_limit: 1G }
      standard:
        display_name: "Standard"
        description: "1 CPU, 2 GB"
        resources: { cpu_guarantee: 0.5, cpu_limit: 1, mem_guarantee: 1G, mem_limit: 2G }
      large:
        display_name: "Large"
        description: "2 CPU, 8 GB"
        warning: "Use only for large datasets"
        resources: { cpu_guarantee: 1, cpu_limit: 2, mem_guarantee: 4G, mem_limit: 8G }
grader:
  compute:
    ...
```

* `display_name` and `description` are required on categories and options; options may also carry `warning` and `metadata`, which are passed on to the hub unchanged.
* `resources` fields (`cpu_guarantee`, `cpu_limit`, `mem_guarantee`, `mem_limit`) map 1:1 to KubeSpawner traits and are all optional. A field no selected option sets is left to KubeSpawner's own configuration.
* A role may be split into several categories (e.g. `cpu` and `memory`), but **each resource field may be set by at most one category** of a role. Settings that must change together belong in one option.
* A term that has no value for a category uses the category's default option. A term whose value is no longer in the catalog is shown as unavailable until an instructor fixes it.

### Workspace presets (`workspace_preset_catalog_file`, optional)

A preset bundles an image with resource options that fit together, so instructors can pick a whole setup at once. The file maps preset names to presets:

```yaml
data-science:
  display_name: "Data science"
  description: "Python with pandas, room for larger datasets"
  image: { family: datascience, tag: "2026-07-01" }
  spawn_role_selections:
    student: { resource_selections: { compute: large } }
    grader: { resource_selections: { compute: large } }

statistics-2026:
  display_name: "Statistics (2026)"
  description: "Image pinned for the whole year"
  image: { family: datascience, tag: "2026-07-01" }
  spawn_role_selections:
    student: { resource_selections: { compute: standard } }
    grader: { resource_selections: { compute: standard } }
```

A preset must name its image tag and select an option for every category of every spawn role; otherwise the catalog fails to load. A new tag is a new version of the preset: semesters that picked it are offered the update. The spawner only passes presets on to `e2x-course-hub`, which copies a preset's values onto a term; spawning never reads them. Without the file there are no presets.

A preset's name (its key) identifies it: semesters store it. `display_name` and `description` can change without affecting spawning; semesters that already picked the preset keep showing the texts from when they picked it. Keep the key. Renaming the key counts as removing the preset: semesters that picked it keep their values and still spawn, but show "No longer offered", and a new semester must pick a workspace instead of copying theirs.

### Profiles (one per role, referenced from `config.yaml`)

Each profile declares the environment variables to inject and which named mounts to attach, using `${{inputs.*}}` placeholders resolved at spawn time from the username, course ID, and term ID. Profiles stay inside the spawner; the hub doesn't see them:

```yaml
environment:
  NB_USER: "${{inputs.username}}"
  NBGRADER_COURSE_ID: "${{inputs.course_id}}-${{inputs.term_id}}"
mounts:
  - student_home
  - nbgrader_exchange_outbound
has_archive_mounts: false
```

### Mount catalog (`mount_catalog_file`)

Declares the volumes available to reference by name from profiles. Three mounts are required (`student_home`, `grader_home`, `course_term`); `archived_term` is automatically derived from `course_term` as read-only. Any further mounts go under `extra`:

```yaml
student_home:
  name: disk2
  mountPath: "/home/${{inputs.username}}"
  subPath: "homes/students/${{inputs.course_id}}-${{inputs.term_id}}/${{inputs.username}}"
  readOnly: false

grader_home:
  name: disk2
  mountPath: "/home/${{inputs.username}}"
  subPath: "homes/graders/${{inputs.username}}"
  readOnly: false

course_term:
  name: disk2
  mountPath: "/home/${{inputs.username}}/courses/${{inputs.course_id}}/${{inputs.course_id}}-${{inputs.term_id}}"
  subPath: "courses/${{inputs.course_id}}/${{inputs.course_id}}-${{inputs.term_id}}"
  readOnly: false

extra:
  nbgrader_exchange_outbound:
    name: disk3
    mountPath: "/srv/nbgrader/exchange/${{inputs.course_id}}-${{inputs.term_id}}/outbound"
    subPath: "nbgrader/exchanges/${{inputs.course_id}}/${{inputs.course_id}}-${{inputs.term_id}}/outbound"
    readOnly: true
```

A profile with `has_archive_mounts: true` (typically graders) additionally gets a read-only `archived_term` mount for every other term in which the user holds the same role, so graders retain read access to past terms of the same course.

### Validating the catalog

Validate the catalog before rolling out a change, e.g. in CI or as a deployment pre-sync step:

```bash
e2x-kubespawner-validate /path/to/config.yaml
```

It prints every problem found across all files and exits with `1`, or prints `Catalog is valid.` and exits with `0`. It checks that:

* every file matches its schema, with no unknown keys,
* every spawn role has a profile, resource categories, and an image in every image family,
* every category's default option exists,
* every workspace preset names an existing image family, tag, role, category and option, and selects an option for every category of every role,
* no resource field is set by two categories of the same role,
* every profile can be resolved: its mounts exist, its placeholders are known, and its mount paths (including archive mounts) don't conflict.

The hub runs the same checks every time it loads the catalog. If the catalog is invalid, the problems are logged and users see a "Course environments are currently unavailable" page.

### Changing the catalog

The catalog files are read again on every spawn page and every catalog request, so edits take effect without restarting the hub. Validate before saving changes to a live catalog: a broken or half-saved file makes the spawn page unavailable until it is fixed.

---

## JupyterHub integration

### 1. Register the catalog provider

`e2x-course-hub` discovers this package's catalog automatically through the `e2x_course_hub.infrastructure_catalog_providers` entry point declared in `pyproject.toml`. Installing the package is enough — no manual wiring is needed on that side.

### 2. Wire up the spawner hooks

In `jupyterhub_config.py`:

```python
from e2x_course_hub_kubespawner._data import JUPYTERHUB_TEMPLATE_PATH, KUBESPAWNER_TEMPLATE_PATH
from e2x_course_hub_kubespawner.hooks import (
    configure_autospawn,
    get_pre_spawn_hook,
    get_profile_list_hook,
)
import os

# set the environment variable pointing to the config.yaml
os.environ["E2X_KUBESPAWNER_CONFIG_FILE"] = "/path/to/my/config.yaml"

# spawn_offering_provider comes from e2x-course-hub
c.KubeSpawner.profile_list = get_profile_list_hook(spawn_offering_provider)
c.KubeSpawner.pre_spawn_hook = get_pre_spawn_hook(spawn_offering_provider)

# Optional: auto-spawn a user's single course without showing the picker
configure_autospawn(c, auto_spawn_single_course=True, auto_spawn_countdown=5)

c.JupyterHub.template_paths = [JUPYTERHUB_TEMPLATE_PATH]
c.KubeSpawner.additional_profile_form_template_paths = [KUBESPAWNER_TEMPLATE_PATH]
```

* `get_profile_list_hook` builds one `profile_list` entry per (course, term) the user has access to, with one selectable choice per role/read-only combination.
* `get_pre_spawn_hook` resolves the chosen offering's image, resources, and volume mounts and applies the mounts to the spawner right before the pod is created (the image and resources are already applied through the `kubespawner_override` returned by the profile list).
* `configure_autospawn` exposes `auto_spawn_single_course`/`auto_spawn_countdown` to the Jinja templates so the spawn page can skip the picker when only one option exists.
* The spawn page shows the current username above the course list, with a hint telling students to give it to their instructor. Override the texts with `c.JupyterHub.template_vars["username_label"]` (default `Username`) and `c.JupyterHub.template_vars["username_hint"]`.

Each selectable choice is identified by a `SpawnChoiceSlug` of the form `<course_id>.<term_id>.<role>[.ro]`, round-tripped through `to_str()`/`from_str()` — this is the value KubeSpawner stores in `user_options["profile-slug"]`.

---

## Development

```bash
git clone https://github.com/Digiklausur/e2x-course-hub-kubespawner.git
cd e2x-course-hub-kubespawner
pip install -e ".[dev,test]"
pre-commit install
pytest
```

---

## License

This project is licensed under the MIT License - see the [LICENSE](LICENSE) file for details.
