# Deploying on Azure Container Apps

**Live app:** https://ev-policy-assistant.salmonriver-c47c310c.centralindia.azurecontainerapps.io/

The app runs as one container on [Azure Container Apps](https://learn.microsoft.com/azure/container-apps/).
GitHub Actions builds the image and publishes it to GitHub Container Registry; Azure pulls it from there.

```mermaid
flowchart LR
    A[Push a tag such as v0.2.0] --> B[GitHub Actions<br/>publish-image.yml]
    B -->|builds linux/amd64 image<br/>with models and index inside| C[ghcr.io<br/>public image]
    C -->|pulled at start| D[Azure Container Apps<br/>Central India]
    E[Groq API key<br/>Azure secret] --> D
    D --> F[Public HTTPS link]
```

## What is running

| | |
|---|---|
| Resource group | `ev-policy-rag` (Central India) |
| Container Apps environment | `ev-policy-rag-env`, Consumption profile only, log storage turned off |
| Container app | `ev-policy-assistant`, public HTTPS ingress to port 7860 |
| Image | `ghcr.io/mohit6603/electric-vehicle-policy-rag:0.2.0` |
| Size | 2 vCPU, 4 GiB memory, 1 replica always running (minimum 1, maximum 1) |
| Secret | `groq-api-key`, passed to the app as `GROQ_API_KEY` |

**Why 4 GiB:** with 1 vCPU and 2 GiB the container was stopped with exit code 137 (out of memory) while it
answered its first question, because the embedding model, re-ranker and index are all loaded then. At 2 vCPU
and 4 GiB the same question runs without a restart.

**Why one replica:** the web app keeps each visitor's follow-up history in memory, so all requests must reach
the same container. Keeping it always on avoids a cold start of about a minute (the image is a 1.1 GB download).

## Cost

Central India list prices (December 2026): $0.000003 per vCPU-second and per GiB-second while idle, $0.000024
per vCPU-second while busy. Idle at 2 vCPU and 4 GiB that is about **$1.56 a day, or $47 for 30 days**, before
the monthly free allowance (180,000 vCPU-seconds and 360,000 GiB-seconds). Images on GitHub Container Registry
are free for public repositories, and no Azure Container Registry or Log Analytics workspace is used.

On an Azure free account with the spending limit on, usage comes out of the trial credit and the card is never
charged; when the credit or the 30 days run out, Azure stops the app instead.

## Deploy it yourself

You need the [Azure CLI](https://learn.microsoft.com/cli/azure/install-azure-cli) and a
[Groq API key](https://console.groq.com/keys).

```sh
# 1. Publish the image: pushing a version tag runs .github/workflows/publish-image.yml
git tag v0.2.0 && git push origin v0.2.0
# On GitHub, make the package public (Packages → package settings) if Azure cannot pull it.

# 2. Sign in and create the resources
az login
az provider register -n Microsoft.App --wait
az group create -n ev-policy-rag -l centralindia
az containerapp env create -n ev-policy-rag-env -g ev-policy-rag -l centralindia --logs-destination none

# 3. Create the app (replace YOUR_GROQ_KEY)
az containerapp create -n ev-policy-assistant -g ev-policy-rag --environment ev-policy-rag-env \
  --image ghcr.io/mohit6603/electric-vehicle-policy-rag:0.2.0 \
  --ingress external --target-port 7860 \
  --cpu 2 --memory 4Gi --min-replicas 1 --max-replicas 1 \
  --secrets groq-api-key=YOUR_GROQ_KEY --env-vars GROQ_API_KEY=secretref:groq-api-key
```

The command prints the app's address. The first start takes about a minute while Azure pulls the image.

## Day-to-day tasks

**Change the Groq key.** In the portal: *Container Apps → ev-policy-assistant → Settings → Secrets →
groq-api-key → Edit*, save, then *Application → Revisions and replicas →* the active revision *→ Restart*.
Or from the command line:

```sh
az containerapp secret set -n ev-policy-assistant -g ev-policy-rag --secrets groq-api-key=NEW_KEY
az containerapp revision restart -n ev-policy-assistant -g ev-policy-rag \
  --revision $(az containerapp show -n ev-policy-assistant -g ev-policy-rag --query properties.latestRevisionName -o tsv)
```

**Release a new version.** Push a new tag (for example `v0.3.0`), wait for the *Publish image* workflow, then:

```sh
az containerapp update -n ev-policy-assistant -g ev-policy-rag \
  --image ghcr.io/mohit6603/electric-vehicle-policy-rag:0.3.0
```

**Check health and logs.** Log storage is off, so logs are live only:

```sh
az containerapp replica list -n ev-policy-assistant -g ev-policy-rag -o table   # state and restart count
az containerapp logs show -n ev-policy-assistant -g ev-policy-rag --tail 50      # app output
az containerapp logs show -n ev-policy-assistant -g ev-policy-rag --type system --format json   # restarts, probes
```

**Spend less.** `az containerapp update -n ev-policy-assistant -g ev-policy-rag --min-replicas 0` lets the app
stop when idle; the next visitor then waits about a minute. To remove everything:
`az group delete -n ev-policy-rag`.
