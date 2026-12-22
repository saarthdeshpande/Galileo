#!/usr/bin/env bash
# Teardown the Online Boutique benchmark

kubectl delete -f "$(dirname "$0")/manifest.yaml"

# Wait for the pods to be terminated
sleep 30s
