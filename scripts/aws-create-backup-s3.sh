#!/usr/bin/env bash
# Create the AidJobs backup S3 bucket and put-only IAM user (W-64 / T1-02).
# Run in AWS CloudShell (Singapore). Prints the access key once — copy into SecretStore;
# do not paste the secret into chat.
set -euo pipefail

BUCKET=aidjobs-db-backups
REGION=ap-southeast-1
USER=aidjobs-backup-uploader
POLICY_NAME=aidjobs-backup-uploader-put

echo "Creating bucket s3://$BUCKET in $REGION (idempotent)..."
if aws s3api head-bucket --bucket "$BUCKET" 2>/dev/null; then
  echo "bucket already exists"
else
  aws s3api create-bucket \
    --bucket "$BUCKET" \
    --region "$REGION" \
    --create-bucket-configuration LocationConstraint="$REGION"
fi

aws s3api put-public-access-block --bucket "$BUCKET" --public-access-block-configuration \
  'BlockPublicAcls=true,IgnorePublicAcls=true,BlockPublicPolicy=true,RestrictPublicBuckets=true'

aws s3api put-bucket-versioning --bucket "$BUCKET" \
  --versioning-configuration Status=Enabled

echo "Creating IAM user $USER (idempotent)..."
aws iam create-user --user-name "$USER" 2>/dev/null || echo "user already exists"

POLICY_DOC=$(cat <<EOF
{
  "Version": "2012-10-17",
  "Statement": [
    {
      "Sid": "ListBucket",
      "Effect": "Allow",
      "Action": ["s3:ListBucket"],
      "Resource": "arn:aws:s3:::${BUCKET}"
    },
    {
      "Sid": "PutObjects",
      "Effect": "Allow",
      "Action": ["s3:PutObject"],
      "Resource": "arn:aws:s3:::${BUCKET}/*"
    }
  ]
}
EOF
)

aws iam put-user-policy \
  --user-name "$USER" \
  --policy-name "$POLICY_NAME" \
  --policy-document "$POLICY_DOC"

echo
echo "Creating ONE access key (shown once below). Copy into SecretStore on the PC."
echo "Vault names: AIDJOBS_BACKUP_S3_BUCKET=$BUCKET"
echo "             AWS_ACCESS_KEY_ID=<AccessKeyId>"
echo "             AWS_SECRET_ACCESS_KEY=<SecretAccessKey>"
echo
aws iam create-access-key --user-name "$USER" --output json

echo
echo "Done. Verify: aws s3 ls s3://$BUCKET"
