#!/bin/sh
# Sign go/dist/checksums.txt with a key in AWS KMS and check the result as a server would.
#
#   scripts/sign-programs.sh <ARN of the key> <its public half in base64>
set -eu
KEY=${1:?Name the key in AWS KMS}
PUBLIC=${2:?Give the public half of the key, as the installer has it}
cd "$(dirname "$0")/../go/dist"

openssl dgst -sha256 -binary checksums.txt >digest
aws kms sign --key-id "$KEY" --message fileb://digest --message-type DIGEST \
    --signing-algorithm ECDSA_SHA_256 --query Signature --output text | base64 -d >checksums.txt.sig
rm digest
{
    echo "-----BEGIN PUBLIC KEY-----"
    printf '%s\n' "$PUBLIC" | fold -w 64
    echo "-----END PUBLIC KEY-----"
} >key.pem
openssl dgst -sha256 -verify key.pem -signature checksums.txt.sig checksums.txt
rm key.pem
