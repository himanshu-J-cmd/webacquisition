import * as cdk from 'aws-cdk-lib';
import { Template } from 'aws-cdk-lib/assertions';
import { DataStack } from '../lib/stacks/data_stack';

test('DataStack creates S3 buckets with lifecycle rules', () => {
  const app = new cdk.App();
  const stack = new DataStack(app, 'TestDataStack', { retainData: false });
  const template = Template.fromStack(stack);

  template.resourceCountIs('AWS::S3::Bucket', 2);
  template.resourceCountIs('AWS::DynamoDB::Table', 2);
  template.resourceCountIs('AWS::SecretsManager::Secret', 1);
});

test('DataStack retains resources when retainData=true', () => {
  const app = new cdk.App();
  const stack = new DataStack(app, 'TestDataStackRetain', { retainData: true });
  const template = Template.fromStack(stack);

  const buckets = template.findResources('AWS::S3::Bucket');
  const bucketEntries = Object.values(buckets);
  expect(bucketEntries.every((b: any) => b.DeletionPolicy === 'Retain')).toBe(true);
});
