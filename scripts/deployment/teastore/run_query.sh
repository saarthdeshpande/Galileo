#!/usr/bin/env bash
# Run query for the TeaStore benchmark (landing page, used by check_cluster_health.sh)

showHelp() {
cat << HELP
Usage: <script_name> [-l] [-I <ip>] [-p <port>] [-r <rate>] [-D <dist>]
Run query for the TeaStore benchmark

-h, -help,      --help        Display help
-l, -log,       --log         Whether to log the output
-I, -ip,        --ip          IP address of the application
-p, -port,      --port        Port of the application
-r, -rate,      --rate        Rate of requests per second
-D, -dist,      --dist        Distribution of the workload (exp/norm/zipf)

HELP
}

LOG=0
IP=""
RATE=100
PORT=32000
PERIOD=60
DIST="exp"

options=$(getopt -l "help,log,ip:,port:,rate:,dist:" -o "hlI:p:r:D:" -a -- "$@")

eval set -- "$options"

while true; do
  case "$1" in
  -h|--help)
      showHelp
      exit 0
      ;;
  -l|--log)
      LOG=1
      ;;
  -I|--ip)
      shift
      IP=$1
      ;;
  -p|--port)
      shift
      PORT=$1
      ;;
  -r|--rate)
      shift
      RATE=$1
      ;;
  -D|--dist)
      shift
      DIST=$1
      ;;
  --)
      shift
      break;;
  esac
  shift
done

: "${TESTBED:=$HOME}"
WRK=$TESTBED/DeathStarBench/wrk2/wrk  # built by cloudlab/client_config.sh
URL="http://$IP:$PORT/tools.descartes.teastore.webui/"
echo "Starting the test with URL=$URL"

# Warm-up
$WRK -D exp -t 5 -c 5 -d 20 -L $URL -R 10

sleep 10

# Run queries to log timings
if [[ $LOG -eq 1 ]]; then
  echo "Logging the output to $TESTBED/out"
  mkdir -p $TESTBED/out
  $WRK -D ${DIST} -t 10 -c 10 -d ${PERIOD} -L $URL -R $RATE >> $TESTBED/out/time_teastore_${RATE}.run 2>&1
else
  $WRK -D ${DIST} -t 10 -c 10 -d ${PERIOD} -L $URL -R $RATE
fi
