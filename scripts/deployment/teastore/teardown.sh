#!/usr/bin/env bash
# Teardown the TeaStore benchmark

kubectl delete -f "$(dirname "$0")/manifest.yaml"

# Wait for the pods to be terminated
sleep 30s
