import * as cdk from 'aws-cdk-lib';
import { Match, Template } from 'aws-cdk-lib/assertions';
import { PlatformData } from '../lib/constructs/l3/data';

test('PlatformData creates S3 buckets with lifecycle rules', () => {
  const app = new cdk.App();
  const stack = new cdk.Stack(app, 'TestDataStack');
  new PlatformData(stack, 'Data', { retainData: false });
  const template = Template.fromStack(stack);

  template.resourceCountIs('AWS::S3::Bucket', 2);
  template.resourceCountIs('AWS::S3::BucketPolicy', 2);
  template.resourceCountIs('AWS::DynamoDB::Table', 3);
  template.hasResourceProperties('AWS::S3::Bucket', {
    BucketName: 'testdatastack-l1-cache',
    LifecycleConfiguration: {
      Rules: Match.arrayWith([
        Match.objectLike({
          Status: 'Enabled',
          ExpirationInDays: 90,
        }),
      ]),
    },
    BucketEncryption: {
      ServerSideEncryptionConfiguration: [
        {
          ServerSideEncryptionByDefault: {
            SSEAlgorithm: 'AES256',
          },
        },
      ],
    },
  });
  template.hasResourceProperties('AWS::S3::Bucket', {
    BucketName: 'testdatastack-l2-cache',
    BucketEncryption: {
      ServerSideEncryptionConfiguration: [
        {
          ServerSideEncryptionByDefault: {
            SSEAlgorithm: 'aws:kms',
          },
        },
      ],
    },
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'testdatastack-domain-locks',
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'testdatastack-jobs',
  });
  template.hasResourceProperties('AWS::DynamoDB::Table', {
    TableName: 'testdatastack-token-usage',
  });
  template.hasResourceProperties('AWS::S3::BucketPolicy', {
    PolicyDocument: {
      Statement: Match.arrayWith([
        Match.objectLike({
          Action: 's3:*',
          Effect: 'Deny',
          Condition: {
            Bool: {
              'aws:SecureTransport': 'false',
            },
          },
        }),
      ]),
    },
  });
});

test('PlatformData retains resources when retainData=true', () => {
  const app = new cdk.App();
  const stack = new cdk.Stack(app, 'TestDataStackRetain');
  new PlatformData(stack, 'Data', { retainData: true });
  const template = Template.fromStack(stack);

  const buckets = template.findResources('AWS::S3::Bucket');
  const bucketEntries = Object.values(buckets);
  expect(bucketEntries.every((b: any) => b.DeletionPolicy === 'Retain')).toBe(true);
});
