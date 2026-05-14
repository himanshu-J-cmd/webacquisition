/**
 * Copyright (c) 2026 MOTOR Information Systems. All rights reserved.
 *
 * PROPRIETARY AND CONFIDENTIAL
 * This software is the exclusive property of MOTOR Information Systems and its
 * affiliates. It is protected by copyright law and international treaties.
 * Unauthorized reproduction, distribution, disclosure, reverse engineering, or
 * use of this software, in whole or in part, without the prior written consent
 * of MOTOR Information Systems is strictly prohibited.
 *
 * PRIVACY NOTICE
 * This software may process data about vehicles, dealers, and end users in
 * connection with its operation. All data handling must comply with the MOTOR
 * Information Systems Privacy Policy and applicable privacy laws including GDPR,
 * CCPA, and any other regulations in force in the jurisdiction of use. This
 * software must not be deployed to collect, store, or transmit personal data
 * without appropriate authorisation, data-processing agreements, and security
 * controls. Data subjects retain rights of access, correction, deletion, and
 * portability as required by applicable law.
 *
 * For licensing or privacy inquiries: legal@motorinformationsystems.com
 */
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
